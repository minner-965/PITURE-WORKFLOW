"""Shared preflight for new WeChat productions. Manifest is reviewed shot provenance."""
import hashlib, io, json, math, os, subprocess, tempfile, time
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from PIL import Image, ImageOps, ImageStat

ROOT=Path(__file__).resolve().parents[1]
HISTORY=ROOT/'work/account-series/2025-2026/素材近期记录.json'
FF=ROOT/'_kit/voice/media_tools/ffbin-df95abcb0ce6/win32/ffmpeg.exe'
EXEMPT={'原文证据','持续二维码','同一事物连续步骤','原创图文卡'}
# 人工看过：同一工人、秤桶与连续操作，远近视角不作新素材。
PROVEN_GROUPS={'2026-10-08 164444.mp4':'2026-10-08-秤桶同次拍摄','2026-10-08 164422.mp4':'2026-10-08-秤桶同次拍摄'}
def source_group(path):return PROVEN_GROUPS.get(Path(path).name.casefold(),'')

def dhash(im):
    im=ImageOps.grayscale(im).resize((9,8),Image.Resampling.LANCZOS)
    if ImageStat.Stat(im).stddev[0]<8: return None
    p=list(im.getdata());return f'{sum((p[y*9+x]>p[y*9+x+1])<<(y*8+x) for y in range(8) for x in range(8)):016x}'

def fingerprints(path, at):
    if path.suffix.lower() in {'.png','.jpg','.jpeg','.webp','.bmp'}:
        with Image.open(path) as image: im=ImageOps.exif_transpose(image).convert('RGB')
    else:
        data=subprocess.check_output([str(FF),'-v','error','-ss',str(at),'-i',str(path),'-frames:v','1','-f','image2pipe','-vcodec','png','-'],timeout=60)
        with Image.open(io.BytesIO(data)) as image: im=image.convert('RGB')
    # Center crop catches modest reframing; mirrored full-frame catches simple flips.
    w,h=im.size; crop=im.crop((int(w*.1),int(h*.1),int(w*.9),int(h*.9)))
    return sorted({x for image in (im,ImageOps.mirror(im),crop,ImageOps.mirror(crop)) if (x:=dhash(image))})

def close(a,b):
    return any((int(x,16)^int(y,16)).bit_count()<=4 for x in a for y in b)

def derive(ep):
    ep=Path(ep).resolve()
    explicit=ep/'素材使用清单.json'; custom=ep/'镜头清单.json'
    if custom.is_file():
        source=json.loads(custom.read_text('utf-8-sig')); result=[]
        for shot in source.get('镜头',[]):
            start=float(shot['outputStart']); end=float(shot['outputEnd']); role=shot.get('role','画面')
            a=shot.get('sourceStart'); b=shot.get('sourceEnd')
            item=dict(source=shot['source'],sourceStart=0 if a is None else a,sourceEnd=(end-start) if b is None else b,start=start,end=end,purpose=role,declaredSHA256=shot.get('sha256'))
            if '信息卡' in role:
                item.update(exception='原创图文卡',reason=role)
            elif any(x in role for x in ('二维码','原文','证据')):
                item.update(exception='持续二维码' if '二维码' in role else '原文证据',reason=role)
            result.append(item)
        return result
    if explicit.is_file():return json.loads(explicit.read_text('utf-8-sig')).get('shots',[])
    plan=json.loads((ep/'plan.json').read_text('utf-8-sig'))
    timing=json.loads((ep/'timing.json').read_text('utf-8-sig')) if (ep/'timing.json').is_file() else {}
    scenes=timing.get('scenes',[]); result=[]
    checkpoint=json.loads((ep/'素材断点.json').read_text('utf-8-sig')) if (ep/'素材断点.json').is_file() else {}
    for x in checkpoint.get('shots',[])+checkpoint.get('clips',[]):
        i=int(x.get('scene',0));a=float(x.get('sourceStart',x.get('at',0)))
        if 'frames' in x:
            duration=float(x['frames'])/30;out=float(x.get('startFrame',i*30))/30
        else:
            scene=scenes[i] if i<len(scenes) else {'start':i,'duration':1}
            out=float(scene['start']);duration=float(scene.get('duration',float(scene.get('end',out+1))-out))
        result.append(dict(source=x['path'],sourceStart=a,sourceEnd=a+duration,start=out,end=out+duration,purpose='系列分镜 '+str(i)))
    for group in ('generated','evidence'):
        for x in checkpoint.get(group,[]):
            i=int(x.get('scene',0)); path=(ep/'film/assets'/x['asset']).resolve()
            t=scenes[i] if i<len(scenes) else {'start':i,'end':i+1};a=float(t['start']); b=float(t.get('end',a+float(t.get('duration',1))))
            purpose=x.get('label') or x.get('description') or group
            item=dict(source=str(path),sourceStart=0,sourceEnd=max(.01,b-a),start=a,end=b,purpose=purpose,declaredSHA256=x.get('sha256'))
            if any(word in purpose for word in ('原文','二维码','文件截图')):
                item.update(exception='持续二维码' if '二维码' in purpose else '原文证据',reason=purpose)
            result.append(item)
    if result:return result
    for i,sc in enumerate(plan.get('scenes',[])):
        if not sc.get('media'):continue
        source=(ep/sc['media']).resolve()
        if not source.is_file() and sc.get('libraryPath'):
            root=Path(os.getenv('WW_MEDIA_ROOT',str(ROOT/'_kit/materials')))
            for folder in ('万物荟素材库','万物荟工厂'):
                rel=sc['libraryPath'].replace('万物荟素材库',folder).replace('万物荟工厂',folder)
                candidate=(root/rel).resolve()
                if candidate.is_relative_to(root.resolve()) and candidate.is_file():source=candidate;break
        t=scenes[i] if i<len(scenes) else {'start':i,'end':i+1}
        start=float(t['start']); end=float(t.get('end',start+float(t.get('duration',1)))); source_start=float(sc.get('stillAt',sc.get('mediaStart',0)))
        item=dict(source=str(source),sourceStart=source_start,sourceEnd=source_start+max(end-start,.01),start=start,end=end,purpose=sc.get('headline',sc.get('form','分镜')))
        if sc.get('form')=='document' and sc.get('evidenceUrl'):item.update(exception='原文证据',reason='文件讲解与阅读')
        result.append(item)
    return result

def alternatives(source,used):
    index=ROOT/'work/account-series/2025-2026/素材索引/library.json'
    if not index.is_file():return ''
    try:
        items=json.loads(index.read_text('utf-8-sig')); blocked={os.path.normcase(str(Path(r['source']).resolve())) for r in used if r.get('source')}
        root=ROOT/'_kit/materials'; candidates=[]
        for v in items.values():
            p=root/v['path']
            if p.is_file() and p.parent.resolve()==source.parent.resolve() and p.suffix.lower() in {'.mp4','.mov','.mkv','.m4v','.jpg','.jpeg','.png','.webp'} and os.path.normcase(str(p.resolve())) not in blocked and p.resolve()!=source:
                score=len(set(source.stem)&set(p.stem));candidates.append((score,str(p)))
        candidates.sort(reverse=True)
        return ' 同目录候选仅供人工核对动作、授权及时长：'+'；'.join(p for _,p in candidates[:3]) if candidates else ''
    except (OSError,ValueError,KeyError,TypeError):return ''

def work_identity(directory):
    """Return a verified four-account article identity, otherwise None."""
    try:
        ep=Path(directory).resolve()
        batch=(ROOT/'work/four-accounts-2025-2026').resolve()
        if not ep.is_relative_to(batch):return None
        p=json.loads((ep/'plan.json').read_text('utf-8-sig'))
        account=p.get('account');article=p.get('articleId');url=p.get('source')
        if not isinstance(account,str) or not account.strip() or not isinstance(article,str) or not article.startswith('four-') or not isinstance(url,str):return None
        u=urlsplit(url);q=parse_qs(u.query)
        if u.scheme!='https' or u.hostname!='mp.weixin.qq.com' or u.path!='/s' or any(len(q.get(k,[]))!=1 or not q[k][0] for k in ('__biz','mid','idx','sn')):return None
        return (account,article,tuple(q[k][0] for k in ('__biz','mid','idx','sn')))
    except (OSError,ValueError,TypeError,KeyError):return None

def same_work(a,b):
    left=work_identity(a);right=work_identity(b)
    return bool(left and right and left==right)

def inspect(ep,history=HISTORY):
    ep=Path(ep).resolve(); shots=derive(ep)
    prev=json.loads(history.read_text('utf-8-sig')).get('episodes',[]) if history.exists() else []
    valid=[e for e in prev if e.get('status')!='制作中' or time.time()-e.get('updated',0)<21600]
    recent=[s for e in valid[-20:] if e.get('episode')!=str(ep) and not same_work(ep,e.get('episode','')) for s in e['shots'] if not s.get('exception')]
    # Existing series checkpoints predate this shared ledger; compare their stored source and dHash.
    legacy=ROOT/'work/account-series/2025-2026'
    queue=legacy/'公众号制作队列.json'
    manifests=[]
    if queue.is_file():
        groups=json.loads(queue.read_text('utf-8-sig'))
        rows=sorted(((r.get('累计成片序号',0), ('white' if account=='跨境白皮书' else 'inspection')+f"-{r['序号']:03}") for account,group in groups.items() for r in group['文章'] if r.get('状态') in ('已出片','初版已清理') and r.get('累计成片序号')),reverse=True)
        manifests=[legacy/name/'素材断点.json' for _,name in rows[:20] if (legacy/name/'素材断点.json').is_file()]
    for f in manifests:
        if f.parent.resolve()==ep:continue
        try:
            old=json.loads(f.read_text('utf-8-sig'))
            for shot in old.get('shots',[])+old.get('clips',[])+old.get('generated',[])+old.get('evidence',[]):
                path=shot.get('path') or (str(f.parent/'film/assets'/shot['asset']) if shot.get('asset') else ''); h=shot.get('dhash')
                oldpath=Path(path) if path else None
                oldsha=''
                if oldpath and oldpath.is_file():
                    with oldpath.open('rb') as src:oldsha=hashlib.file_digest(src,'sha256').hexdigest()
                recent.append(dict(group=source_group(path),source=path,identity=os.path.normcase(str(oldpath.resolve())) if oldpath else '',sha256=oldsha,fingerprints=[h] if h else [],purpose='历史双号素材'))
        except (OSError,ValueError,TypeError):pass
    current=[]
    for i,s in enumerate(shots,1):
        source=Path(s['source'])
        if not source.is_absolute():
            local=(ep/source).resolve(); shared=(ROOT/'_kit/materials'/source).resolve()
            source=local if local.is_file() else shared
        else:source=source.resolve()
        if not source.is_file():raise ValueError(f'第{i}镜原片不存在：{source}')
        start,end=float(s['sourceStart']),float(s['sourceEnd']); outstart,outend=float(s['start']),float(s['end'])
        if not all(map(math.isfinite,[start,end,outstart,outend])) or start<0 or end<=start or outstart<0 or outend<=outstart or not str(s.get('purpose','')).strip():raise ValueError(f'第{i}镜区间或用途无效')
        exception=s.get('exception','')
        if exception and (exception not in EXEMPT or not str(s.get('reason','')).strip()):raise ValueError(f'第{i}镜例外须填写允许类别及具体理由')
        with source.open('rb') as stream: sha=hashlib.file_digest(stream,'sha256').hexdigest()
        if s.get('declaredSHA256') and s['declaredSHA256'].lower()!=sha:raise ValueError(f'第{i}镜原片哈希与镜头清单不符：{source}')
        fps=fingerprints(source,(start+end)/2)
        row=dict(group=source_group(source),source=str(source),identity=os.path.normcase(str(source)),sha256=sha,sourceStart=start,sourceEnd=end,start=outstart,end=outend,purpose=s['purpose'],exception=exception,reason=s.get('reason',''),fingerprints=fps)
        still=source.suffix.lower() in {'.png','.jpg','.jpeg','.webp','.bmp'}
        if still and outend-outstart>12 and exception not in ('原文证据','持续二维码','同一事物连续步骤'):
            raise ValueError(f'第{i}镜静态画面持续超过12秒：{source}；请切换讲述画面，确需连续阅读请标注证据用途与理由。')
        for other in current:
            same=(sha==other.get('sha256') or row['identity']==other.get('identity'))
            near=bool(fps and close(fps,other.get('fingerprints',[])))
            adjacent=abs(outstart-other.get('end',-100))<=.15
            permitted=adjacent and exception and other.get('exception') and exception in ('原文证据','持续二维码','同一事物连续步骤')
            group_same=bool(row['group'] and row['group']==other.get('group'))
            source_continuous=abs(start-other.get('sourceEnd',-100))<=.15
            allowed=permitted and (still or source_continuous)
            if (same or near or group_same) and not allowed:
                raise ValueError(f'第{i}镜与本片此前画面重复：{source}；请用不同原片，文件/二维码只保留连续阅读段。')
        if not exception:
            for other in recent:
                if other.get('exception'):continue
                if sha==other.get('sha256') or row['identity']==other.get('identity') or (row['group'] and row['group']==other.get('group',source_group(other.get('source','')))) or (fps and close(fps,other.get('fingerprints',[]))):
                    raise ValueError(f'第{i}镜与已用素材重复或近似：{source}；已用：{other.get("source")}，用途：{other.get("purpose")}。请换独立原片，或仅在允许情形填写例外与理由。'+alternatives(source,current+recent))
        current.append(row)
    return {'episode':str(ep),'shots':current}

def commit(record,history=HISTORY,final=False):
    # Serialize re-check and atomic update across the two production entry points.
    import msvcrt, time
    history.parent.mkdir(parents=True,exist_ok=True)
    lock=history.with_suffix('.lock')
    with lock.open('a+b') as guard:
        if guard.tell()==0:guard.write(b'0');guard.flush()
        deadline=time.monotonic()+60
        while True:
            try:
                guard.seek(0);msvcrt.locking(guard.fileno(),msvcrt.LK_NBLCK,1);break
            except OSError:
                if time.monotonic()>deadline:raise TimeoutError('素材近期记录正被其他制片写入')
                time.sleep(.1)
        try:
            record=inspect(record['episode'],history)
            record.update(status='已核验' if final else '制作中',updated=time.time(),pid=os.getpid())
            data=json.loads(history.read_text('utf-8-sig')) if history.exists() else {'episodes':[]}
            data['episodes']=[x for x in data['episodes'] if x.get('episode')!=record['episode']]+[record]
            with tempfile.NamedTemporaryFile('w',encoding='utf8',dir=history.parent,delete=False,suffix='.tmp') as f:
                json.dump(data,f,ensure_ascii=False,indent=2);name=f.name
            os.replace(name,history)
        finally:
            guard.seek(0);msvcrt.locking(guard.fileno(),msvcrt.LK_UNLCK,1)


def require_covered(record, paths):
    recorded={x['sha256'] for x in record['shots']}
    for path in paths:
        path=Path(path)
        if not path.is_file():raise ValueError(f'实际使用素材不存在：{path}')
        with path.open('rb') as f: sha=hashlib.file_digest(f,'sha256').hexdigest()
        if sha not in recorded:raise ValueError(f'实际使用素材未列入素材使用清单：{path}')


def require_hashes(record, hashes):
    recorded={x['sha256'] for x in record['shots']}
    if set(hashes)-recorded:raise ValueError('实际分镜含未列入素材使用清单的源文件，请补齐清单。')

if __name__ == '__main__':
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument('action',choices=['reserve','final']);parser.add_argument('episode',type=Path)
    args=parser.parse_args()
    try:
        record=inspect(args.episode);commit(record,final=args.action=='final')
        print('素材核验通过：',len(record['shots']),'镜')
    except (ValueError,OSError,KeyError,subprocess.SubprocessError) as e:
        raise SystemExit('素材核验失败：'+str(e))
