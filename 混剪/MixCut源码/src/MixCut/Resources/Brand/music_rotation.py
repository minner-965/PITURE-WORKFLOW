"""Persistent allocation of approved factory music."""
from runtime_paths import path as runtime_path
import json
import hashlib
import os
from pathlib import Path
from store import DATA, ROOT


def reserve_music(db, identity, *, topic=None, allow_supplement=False):
    """Allocate approved audio. Supplement only when the local library has a gap."""
    from music_pipeline import start as start_music_audit
    start_music_audit()
    from runtime_root import runtime_root
    import subprocess, sys
    rules=Path(os.environ.get('MIXCUT_MATRIX_WORKSPACE',str(ROOT))) / 'WHFactory/project/work/wanwuhui_1125/制作规则.json'
    music=json.loads(rules.read_text('utf-8-sig'))['music']
    library=Path(music['library_root'])
    db.execute('CREATE TABLE IF NOT EXISTS music_withdrawn (track TEXT PRIMARY KEY, reason TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS music_rotation (identity TEXT PRIMARY KEY, track TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS music_selection_evidence (identity TEXT PRIMARY KEY, data TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS music_selection_history (id INTEGER PRIMARY KEY, identity TEXT NOT NULL, track TEXT NOT NULL)')
    excluded=set(music.get('withdrawn_tracks', [])) | {r[0] for r in db.execute('SELECT track FROM music_withdrawn')}
    discovered=[p.name for p in sorted(library.iterdir()) if p.is_file() and p.suffix.lower() in ('.mp3','.m4a')]
    approved=[name for name in discovered if name not in excluded and str(library/name) not in excluded]
    analysis=Path(os.environ.get('MIXCUT_MUSIC_ANALYSIS',str(runtime_root()/'内容生产数据'/'配乐库'/'bgm音频分析.json')))
    def load_report():
        try: return json.loads(analysis.read_text('utf-8-sig'))
        except (OSError,ValueError): return {}
    report=load_report()
    known={(Path(r['file']).name,r['sha256']) for r in report.get('tracks',[]) if r.get('decoded')}
    wanted={(name,hashlib.sha256((library/name).read_bytes()).hexdigest()) for name in discovered}
    if wanted != known or any(r.get('full_track_features',{}).get('version')!=2 for r in report.get('tracks',[]) if r.get('decoded')):
        python=Path(str(runtime_path('studio_python')))
        analyzer=Path(__file__).with_name('music_analyze.py')
        env=dict(os.environ, MIXCUT_MUSIC_ROOT=str(library), MIXCUT_MUSIC_ANALYSIS=str(analysis), PYTHONPATH=str(runtime_path('workspace') / '万物荟/WWHP/tools/studio-packages'))
        subprocess.run([str(python),str(analyzer)],env=env,check=True,timeout=1800,capture_output=True)
        report=load_report()
        actual={(Path(r['file']).name,r['sha256']) for r in report.get('tracks',[]) if r.get('decoded')}
        if wanted != actual: raise ValueError('配乐库在分析期间发生变化，请重试')
    proof_hash=hashlib.sha256(analysis.read_bytes()).hexdigest() if analysis.is_file() else None
    full_review=Path(os.environ.get('MIXCUT_MUSIC_FULL_REVIEW',str(runtime_root()/'内容生产数据'/'配乐库'/'全曲人声复核.json')))
    try:
        reviews=json.loads(full_review.read_text('utf-8-sig'));full_sha=hashlib.sha256(full_review.read_bytes()).hexdigest()
    except (OSError,ValueError): reviews={};full_sha=None
    from music_manual_review import apply_manual_review
    review_by_sha={r['sha256']:apply_manual_review(r) for r in reviews.get('tracks',[]) if r.get('sha256')}
    mood_path=Path(os.environ.get('MIXCUT_MUSIC_MOOD',str(runtime_root()/'内容生产数据'/'配乐库'/'全曲情绪分析.json')))
    try:
        mood_report=json.loads(mood_path.read_text('utf-8-sig')); mood_sha=hashlib.sha256(mood_path.read_bytes()).hexdigest()
    except (OSError,ValueError):mood_report={};mood_sha=None
    wanted_hashes={sha for _,sha in wanted}
    moods={r['sha256']:r for r in mood_report.get('tracks',[]) if r.get('scores') and r.get('sha256') in wanted_hashes}
    if not {sha for _,sha in wanted}.issubset(moods):moods={}
    from music_profile import build_profiles
    profiles=build_profiles(report.get('tracks',[]),list(moods.values()))
    by_name={Path(row['file']).name:row for row in report.get('tracks',[]) if row.get('decoded')}
    subject=str(topic or '通用工厂口播')
    if any(k in subject for k in ('审核','审慎','合规','标签','法规','风险')):
        style,target='审慎稳健',90
    elif any(k in subject for k in ('舒缓','宁静','安静','科普','实验室')):
        style,target='舒缓稳健',82
    elif any(k in subject for k in ('活泼','节庆','欢快','开箱','促销')):
        style,target='明快活泼',118
    else:
        style,target='明亮稳健',100
    candidates=[]
    for track in approved:
        path=library/track
        if not path.is_file():continue
        digest=hashlib.sha256(path.read_bytes()).hexdigest();row=by_name.get(path.name)
        if path.suffix=='.source':
            side=path.with_suffix('.json')
            if not side.is_file():continue
            try:receipt=json.loads(side.read_text('utf8'))
            except (OSError,ValueError):continue
            if receipt.get('status')!='已批准' or receipt.get('sha256')!=digest:continue
        if not row or row.get('sha256')!=digest:
            raise ValueError(f'配乐文件在分析后发生变化：{path}')
        review=review_by_sha.get(digest,{})
        if review.get('status')=='确认唱歌' and any(isinstance(w.get('start_seconds'),(int,float)) and isinstance(w.get('end_seconds'),(int,float)) and w['end_seconds']>w['start_seconds'] and w.get('evidence') for w in review.get('windows',[])):
            continue
        scores=row['scores'];bpm=row.get('full_track_features',{}).get('bpm_estimate',row.get('bpm_estimate'));contrast=scores.get('contrast',-20)
        warmth=(scores.get('business',0)*.45+scores.get('brand',0)*.35+scores.get('sunny',0)*.20)
        if style=='舒缓稳健':warmth=scores.get('business',0)*.45+scores.get('keys',0)*.35+scores.get('brand',0)*.20
        if style=='明快活泼':warmth=scores.get('sunny',0)*.55+scores.get('pop',0)*.25+scores.get('brand',0)*.20
        full_mood=row.get('full_track_features',{}).get('estimated_mood')
        acoustic=row.get('full_track_features',{});mood_data=moods.get(digest)
        if mood_data:
            # Within-library relative ranks retain continuous differences rather than buckets.
            p=profiles[digest]; ranks=p['ranks'];v=p['relative_scores']; speed=ranks['bpm_estimate'];bright=ranks['spectral_centroid_hz']
            vectors={'舒缓稳健':v['舒缓稳静'], '审慎稳健':v['审慎专注'], '明快活泼':v['明快活跃'],
                     '明亮稳健':1.1*ranks['focused']+ranks['active']+.2*bright-.5*ranks['tense']-.2*abs(speed-.55)}
            fit=vectors[style]*20
        else:fit=contrast*.6+warmth*.4-(abs(bpm-target)*.20 if bpm is not None else 30)
        voice_ok=review.get('status')=='全曲复核未确认唱歌'
        mood_ok=bool(mood_data)
        rhythm_ok=bpm is not None and abs(bpm-target)<=25
        gaps=[]
        if not mood_ok:gaps.append(style+'情绪')
        if not rhythm_ok:gaps.append('目标节奏')
        if not voice_ok:gaps.append('明确无明显人声')
        candidates.append({'track':track,'row':row,'review':review,'mood_data':mood_data,'score':round(fit,3),'gaps':gaps,'sha':digest,'perfect':not gaps})
    supplement_reason = None
    if allow_supplement and not any(candidate['perfect'] for candidate in candidates):
        from music_intake import auto_supplement
        try:
            track = auto_supplement('企业宣传纯音乐' if style in ('明亮稳健','审慎稳健') else '轻快商务 BGM',
                                    excluded=excluded)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            supplement_reason = str(error)
        else:
            receipt = json.loads(track.with_suffix('.json').read_text('utf8'))
            digest = hashlib.sha256(track.read_bytes()).hexdigest()
            if receipt.get('status') != '已批准' or receipt.get('sha256') != digest:
                raise ValueError('抖音配乐入库证据无效')
            row = receipt['analysis']
            candidates.append({'track':str(track),'row':row,'review':receipt['vocal_review'],
                               'mood_data':None,'score':max((x['score'] for x in candidates),default=0)+5,
                               'gaps':[],'sha':digest,'perfect':True,'source':receipt['source']})
    if not candidates:
        raise ValueError(supplement_reason or '所有本地配乐均不可读取、未通过来源验收或已明确撤回')
    choices={x['track']:x for x in candidates}
    db.commit()
    try:
        db.execute('BEGIN IMMEDIATE')
        old=db.execute('SELECT track FROM music_rotation WHERE identity=?',(identity,)).fetchone()
        evidence=db.execute('SELECT data FROM music_selection_evidence WHERE identity=?',(identity,)).fetchone()
        previous=json.loads(evidence[0]) if evidence else None
        reusable=bool(old and old[0] in choices and previous and previous.get('selection_version')==5 and previous.get('topic')==subject and previous.get('track_sha256')==choices[old[0]]['sha'] and previous.get('analysis_sha256')==proof_hash and previous.get('full_vocal_review_sha256')==full_sha and previous.get('mood_analysis_sha256')==mood_sha)
        if reusable:track=old[0]
        else:
            last=db.execute('SELECT track FROM music_selection_history WHERE identity<>? ORDER BY id DESC LIMIT 1',(identity,)).fetchone()
            if not last:last=db.execute('SELECT track FROM music_rotation WHERE identity<>? ORDER BY rowid DESC LIMIT 1',(identity,)).fetchone()
            pool=[x for x in candidates if not last or x['track']!=last[0]] or candidates
            best=max(x['score'] for x in pool);pool=[x for x in pool if x['score']>=best-4]
            counts={t:n for t,n in db.execute('SELECT track,COUNT(*) FROM music_selection_history GROUP BY track')}
            picked=min(pool,key=lambda x:(counts.get(x['track'],0),-x['score'],Path(x['track']).name));track=picked['track'];row=picked['row']
            detail={'selection_version':5,'topic':subject,'style':style,'target_bpm':target,'analysis':str(analysis) if report else None,'analysis_sha256':proof_hash if report else None,'mood_analysis_sha256':mood_sha,'mood_full':picked['mood_data'],
                'track_sha256':picked['sha'],'scores':row['scores'],'bpm_estimate':row.get('bpm_estimate'),
                'mood':profiles.get(picked['sha'],{}).get('label','待分析'),'mood_profile':profiles.get(picked['sha']),'vocal':row.get('vocal'),'selection_score':picked['score'],
                'gap':None if not picked['gaps'] else '缺少：'+'、'.join(picked['gaps']),
                'supplement_reason':supplement_reason,'external_source':picked.get('source'),
                'full_vocal_review':str(full_review) if full_review else None,'full_vocal_review_sha256':full_sha if report else None,
                'vocal_full_review':picked['review'] or {'status':'待核','reason':'缺少有效全曲复核'},
                'full_track_features':row.get('full_track_features'),
                'limitations':'音色与动态为全曲信号估计；CLAP 全曲分窗相似度不是概率；人声以全曲复核为准'}
            db.execute('INSERT INTO music_rotation(identity,track) VALUES (?,?) ON CONFLICT(identity) DO UPDATE SET track=excluded.track',(identity,track))
            db.execute('INSERT INTO music_selection_evidence(identity,data) VALUES (?,?) ON CONFLICT(identity) DO UPDATE SET data=excluded.data',(identity,json.dumps(detail,ensure_ascii=False)))
            db.execute('INSERT INTO music_selection_history(identity,track) VALUES (?,?)',(identity,track))
        db.commit()
    except BaseException:
        db.rollback();raise
    return library/track


def music_selection_details(db, identity):
    db.execute('CREATE TABLE IF NOT EXISTS music_selection_evidence (identity TEXT PRIMARY KEY, data TEXT NOT NULL)')
    row=db.execute('SELECT data FROM music_selection_evidence WHERE identity=?',(identity,)).fetchone()
    return json.loads(row[0]) if row else None


def withdraw_music(db, track, reason):
    """Withdraw a muted track and return allocated identities for follow-up."""
    if not track or not reason.strip():
        raise ValueError('须填写曲目和撤回原因')
    db.execute('CREATE TABLE IF NOT EXISTS music_withdrawn (track TEXT PRIMARY KEY, reason TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS music_rotation (identity TEXT PRIMARY KEY, track TEXT NOT NULL)')
    with db:
        db.execute('INSERT OR REPLACE INTO music_withdrawn VALUES (?,?)', (track, reason))
    identities = [identity for identity, assigned in db.execute('SELECT identity, track FROM music_rotation ORDER BY rowid')
                  if assigned == track or Path(assigned).name == Path(track).name]
    films = []
    exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='script_batches'").fetchone()
    if exists:
        for row in db.execute('SELECT data FROM script_batches'):
            batch = json.loads(row[0])
            for item in batch.get('items', []):
                film = item.get('film') or {}
                audio = film.get('audio') or {}
                if Path(audio.get('source') or '').name == Path(track).name and film.get('file'):
                    films.append(str(DATA / '整篇成片' / batch['id'] / film['file']))
    return {'identities': identities, 'films': films}


