import argparse, hashlib, json, os, shutil, sqlite3, tempfile, uuid
from pathlib import Path
from contextlib import closing
from science_history import REGISTRY, digest, key_for, postrender, read, save, transaction

# Only named reviewed artifacts are eligible; source pictures and artwork stay in place.
ALLOWED={'成片.mp4','成片.srt','captions.srt','picture.mp4','picture.json','picture-plan.json','captions.srt','口播稿.md','music.wav','timing.json','干声字幕对齐.json','visual-project.json','画面质检.json','每秒帧总览.jpg','创作方向.json','配乐创作.json','配乐听感核对.json','验收.json','verified.json','风格断点.json'}
REQUIRED={'成片.mp4','成片.srt','picture.mp4','picture.json','picture-plan.json','captions.srt','口播稿.md','music.wav','timing.json','干声字幕对齐.json','visual-project.json','picture-plan.json','验收.json','口播稿.md','画面质检.json','创作方向.json','配乐创作.json'}

def _state(db):
    rows=db.execute('SELECT id,stage,stamp,sha,data FROM works ORDER BY id').fetchall()
    return hashlib.sha256(json.dumps(rows,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

def _items(review, final):
    items=[]
    for name in sorted(ALLOWED):
        p=review/name
        if p.is_file(): items.append((p,final/name))
        elif name in REQUIRED: raise ValueError('缺少验收文件 '+str(p))
    chart=read(review/'picture-plan.json'); timing=read(review/'timing.json'); receipt=read(review/'验收.json')
    expected={'filmSHA256':review/'成片.mp4','planSHA256':review/'plan.json','srtSHA256':review/'成片.srt','scriptSHA256':review/'口播稿.md'}
    if any(receipt.get(k)!=digest(path) for k,path in expected.items()): raise ValueError('成片验收文件哈希不符')
    if chart.get('planSHA256')!=digest(review/'plan.json') or chart.get('visualProjectSHA256')!=digest(review/'visual-project.json'):
        raise ValueError('picture-plan 不是当前逐镜工程')
    for name in ('plan.json','narration.wav'):
        if not (review/name).is_file() or not (final/name).is_file() or digest(review/name)!=digest(final/name):
            raise ValueError('原工程计划或干声与验收文件不符: '+name)
    if timing.get('planSHA256')!=digest(review/'plan.json') or timing.get('narrationSHA256')!=digest(review/'narration.wav'):
        raise ValueError('时间轴与计划或干声不符')
    project=read(review/'visual-project.json')
    for shot in project['shots']:
        for suffix in ('.mp4','.engine.json'):
            rel=Path('directed/shots')/(shot['id']+suffix)
            if Path(shot['id']).name != shot['id']: raise ValueError('无效镜号')
            src=review/rel
            if not src.is_file(): raise ValueError('缺少逐镜证据 '+str(src))
            items.append((src,final/rel))
            if suffix=='.engine.json':
                proof=read(src)
                shot_file=review/'directed/shots'/(shot['id']+'.mp4')
                if proof.get('sha256')!=digest(shot_file) or proof.get('engine')!=shot['engine'] or proof.get('frames')!=shot['frames']:
                    raise ValueError('逐镜成品与引擎签收不符: '+shot['id'])
                if not proof.get('inputs'): raise ValueError('逐镜签收缺少输入闭包: '+shot['id'])
                for name,expected in proof.get('inputs',{}).items():
                    original=(final/name).resolve()
                    if not original.is_relative_to(final) or not original.is_file() or digest(original)!=expected:
                        raise ValueError('原工程源码与验收逐镜证据不符: '+str(original))
    audio=review/'audio-master'
    required_audio=('voice-master.wav','music-master.wav','mix.wav','premaster-float.wav','limited.wav')
    if any(not (audio/name).is_file() for name in required_audio): raise ValueError('缺少通过混音的完整分轨: '+str(audio))
    for path in sorted(audio.rglob('*')):
        if path.is_file(): items.append((path,final/'audio-master'/path.relative_to(audio)))
    # Replace the legacy combined film asset with exactly the mix used by finish.py.
    items.append((audio/'mix.wav',final/'film/assets/mix.wav'))
    new_paths={dst.resolve() for _,dst in items}
    old_audio=final/'audio-master'
    if old_audio.is_dir():
        for stale in old_audio.rglob('*'):
            if stale.is_file() and stale.resolve() not in new_paths: items.append((None,stale))
    return items

def promote_pair(pairs, journal, registry=REGISTRY):
    """Revalidate in a DB snapshot, then replace reviewed files and two records with rollback."""
    pairs=[(Path(a).resolve(),Path(b).resolve()) for a,b in pairs]
    registry=Path(registry).resolve(); journal=Path(journal).resolve()
    if len(pairs)!=2 or not registry.is_file(): raise ValueError('必须提供两篇和现有正式登记')
    keys=[key_for(a) for a,b in pairs]
    if len(set(keys))!=2 or any(key_for(a)!=key_for(b) for a,b in pairs): raise ValueError('临时和原工程的文章键不一致或重复')
    if any(a==b or not a.is_dir() or not b.is_dir() for a,b in pairs): raise ValueError('工程路径无效')
    items=[item for a,b in pairs for item in _items(a,b)]
    journal.mkdir(parents=True,exist_ok=False)
    original=journal/'registry-before.sqlite3'; shadow=journal/'working.sqlite3'
    with closing(sqlite3.connect(registry,timeout=60)) as src,closing(sqlite3.connect(original)) as dst: src.backup(dst)
    shutil.copy2(original,shadow)
    with closing(sqlite3.connect(original)) as db: initial=_state(db)
    with transaction(shadow) as db:
        for k in keys: db.execute('DELETE FROM works WHERE id=?',(k,))
    with closing(sqlite3.connect(shadow)) as db:
        history_count=db.execute("SELECT count(*) FROM works WHERE stage<>'reserved'").fetchone()[0]
    if history_count<43: raise ValueError(f'隔离历史仅 {history_count} 条，少于要求的 43 条')
    reports=[]
    for n,(ep,final) in enumerate(pairs,1):
        report=journal/f'{n}-创作复核.json'
        postrender(ep,ep/'成片.mp4',ep/'music.wav',registry=shadow,report_path=report)
        reports.append((report,final/'创作复核.json'))
    # Re-run first after second is registered, so both compare to each other.
    ep,_=pairs[0]
    postrender(ep,ep/'成片.mp4',ep/'music.wav',registry=shadow,report_path=reports[0][0])
    for index,(report,_) in enumerate(reports):
        data=read(report); other=read(pairs[1-index][0]/'plan.json')['title']
        if (len(data.get('visual',[]))<min(100,history_count+1) or len(data.get('music',[]))<history_count+1 or
            not any(x.get('title')==other for x in data.get('visual',[])) or
            not any(x.get('title')==other for x in data.get('music',[]))):
            raise ValueError('两篇没有互相比较且覆盖全部历史')
    items+=reports
    with closing(sqlite3.connect(shadow)) as db:
        rows=[db.execute('SELECT id,stage,stamp,sha,data FROM works WHERE id=?',(k,)).fetchone() for k in keys]
    if any(not r or r[1]!='verified' for r in rows): raise ValueError('隔离登记未通过')
    rows=[(r[0],r[1],r[2],r[3],json.dumps(dict(json.loads(r[4]),episode=str(final)),ensure_ascii=False,separators=(',',':'))) for r,(_,final) in zip(rows,pairs)]
    files=[]
    for i,(src,dst) in enumerate(items):
        if src is not None and not src.is_file(): raise ValueError('输入文件缺失 '+str(src))
        backup=journal/'old'/str(i);new=journal/'new'/str(i)
        backup.parent.mkdir(exist_ok=True);new.parent.mkdir(exist_ok=True)
        if dst.is_file(): shutil.copy2(dst,backup)
        if src is not None:
            shutil.copy2(src,new)
            if digest(src)!=digest(new): raise ValueError('输入复制校验失败')
            if dst.name == '验收.json':
                receipt = read(new)
                evidence = receipt.get('mix', {}).get('evidence', {})
                for key in ('voice_master','music_master','effects_master','mix_master','source'):
                    if key not in evidence:
                        continue
                    recorded = Path(evidence[key])
                    if recorded.is_absolute() and recorded.is_relative_to(src.parent):
                        evidence[key] = str(dst.parent / recorded.relative_to(src.parent))
                save(new, receipt)
        files.append({'dst':str(dst),'backup':str(backup) if backup.exists() else None,'new':str(new) if src is not None else None,'sha256':digest(new) if src is not None else None})
    save(journal/'manifest.json',{'id':str(uuid.uuid4()),'registry':str(registry),'keys':keys,'files':files,'newRows':rows,'state':'prepared'})
    changed=[]
    try:
        with transaction(registry) as db:
            if _state(db)!=initial: raise RuntimeError('正式登记已变化，请重新验收')
            for f in files:
                dest=Path(f['dst']);dest.parent.mkdir(parents=True,exist_ok=True)
                if f['new']:
                    with tempfile.NamedTemporaryFile(dir=dest.parent,delete=False) as tmp: tmpname=Path(tmp.name)
                    shutil.copyfile(f['new'],tmpname);os.replace(tmpname,dest);changed.append(f)
                    if digest(dest)!=f['sha256']: raise ValueError('最终文件校验失败')
                else:
                    dest.unlink(missing_ok=True);changed.append(f)
            for row in rows:
                db.execute('INSERT INTO works VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET stage=excluded.stage,stamp=excluded.stamp,sha=excluded.sha,data=excluded.data',row)
    except BaseException:
        for f in reversed(changed):
            dest=Path(f['dst'])
            if f['backup']: shutil.copy2(f['backup'],dest)
            else: dest.unlink(missing_ok=True)
        raise
    manifest=read(journal/'manifest.json');manifest['state']='committed';save(journal/'manifest.json',manifest)
    return {'registry':str(registry),'keys':keys,'journal':str(journal),'reports':[str(x[1]) for x in reports]}

def rollback(journal):
    journal=Path(journal).resolve();manifest=read(journal/'manifest.json')
    registry=Path(manifest['registry']); keys=manifest['keys']
    with closing(sqlite3.connect(journal/'registry-before.sqlite3')) as db:
        previous=[db.execute('SELECT id,stage,stamp,sha,data FROM works WHERE id=?',(k,)).fetchone() for k in keys]
    with transaction(registry) as db:
        current=[db.execute('SELECT id,stage,stamp,sha,data FROM works WHERE id=?',(k,)).fetchone() for k in keys]
        expected=[tuple(x) for x in manifest['newRows']]
        old=[tuple(x) if x else None for x in previous]
        if current!=expected and current!=old: raise RuntimeError('登记已被其他操作更改，拒绝回滚')
        for f in reversed(manifest['files']):
            dest=Path(f['dst']); backup=f['backup']
            if backup:
                with tempfile.NamedTemporaryFile(dir=dest.parent,delete=False) as tmp: tmpname=Path(tmp.name)
                shutil.copyfile(backup,tmpname);os.replace(tmpname,dest)
            else: dest.unlink(missing_ok=True)
        for key,row in zip(keys,previous):
            if row: db.execute('INSERT INTO works VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET stage=excluded.stage,stamp=excluded.stamp,sha=excluded.sha,data=excluded.data',row)
            else: db.execute('DELETE FROM works WHERE id=?',(key,))
    manifest['state']='rolled_back';save(journal/'manifest.json',manifest)
    return {'journal':str(journal),'state':'rolled_back'}

def main():
    p=argparse.ArgumentParser();p.add_argument('--pair',nargs=2,action='append',metavar=('REVIEW','FINAL'));p.add_argument('--journal',type=Path,required=True);p.add_argument('--registry',type=Path,default=REGISTRY);p.add_argument('--rollback',action='store_true');a=p.parse_args()
    if a.rollback: result=rollback(a.journal)
    else:
        if not a.pair: p.error('提升需要两个 --pair')
        result=promote_pair(a.pair,a.journal,a.registry)
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=='__main__': main()
