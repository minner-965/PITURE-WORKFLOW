"""Place independently verified short effects at measured frame boundaries."""
import hashlib, json, subprocess, os, sqlite3, time
from contextlib import closing
from pathlib import Path
import numpy as np
from media_index import FF
from sound import RATE
AUTHORITY=Path('F:/codex/矩阵制片/内容生产数据/特效音分类.json')

def _approved_history():
    """Count films whose QC receipt matches their recorded film digest."""
    from collections import deque
    root=Path(os.environ.get('MIXCUT_CONTENT_DATA','F:/codex/矩阵制片/内容生产数据'))/'整篇成片'
    result=deque(maxlen=96)
    for manifest in sorted(root.glob('*/成片验收.json'),key=lambda p:p.stat().st_mtime):
        try: data=json.loads(manifest.read_text('utf-8-sig'))
        except (OSError,ValueError):continue
        for item in data.get('films',[]):
            film=item.get('film') or {};qc=film.get('quality_check') or {}
            if not qc.get('passed') or qc.get('sha256')!=film.get('sha256'):continue
            for event in (film.get('audio') or {}).get('sound_effects',{}).get('events',[]):
                if event.get('sha256'):result.append(event['sha256'])
    return list(result)

def limit_effect_event(clip, voice, at, target_db=12.0):
    """Use the absolute QC time grid; keep one constant gain per source event."""
    factor=1.0
    end=at+len(clip)
    for start in range((at//4800)*4800, min(len(voice),end+4799), 4800):
        if start+4800>len(voice):break
        left=max(start,at);right=min(start+4800,end)
        if right<=left:continue
        reference=voice[start:start+4800]
        vr=float(np.sqrt(np.mean(reference**2)))
        window=clip[left-at:right-at]
        # Zero-pad the partial event to measure on the exact QC window.
        er=float(np.sqrt(np.sum(window**2)/(4800*clip.shape[1])))
        if vr>.005 and er>1e-8:
            factor=min(factor,vr*10**(-target_db/20)/er)
    return clip*factor, factor


def make_effects(stage,req,voice,enabled):
    if not enabled:return _make_effects(stage,req,voice,enabled,None,[])
    history=Path(os.environ.get('MIXCUT_EFFECT_HISTORY', 'F:/codex/WHFactory/runtime/mixcut-store/内容生产数据/特效音轮换.sqlite3'))
    history.parent.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(history,timeout=30)) as db:
        db.execute('CREATE TABLE IF NOT EXISTS reservations (id INTEGER PRIMARY KEY, identity TEXT, sha TEXT, created REAL)')
        db.execute('BEGIN IMMEDIATE')
        db.execute('DELETE FROM reservations WHERE created<?',(time.time()-7200,))
        try:
            out,result=_make_effects(stage,req,voice,enabled,db,_approved_history())
            db.commit();return out,result
        except BaseException:
            db.rollback();raise

def _make_effects(stage, req, voice, enabled, db, actual_history):
    n=len(voice); out=np.zeros((n,2),dtype=np.float64)
    authority=AUTHORITY
    result={'enabled':bool(enabled),'events':[],'authority':str(authority)}
    if not enabled:return out,result
    if not authority.is_file():
        result['reason']='未找到已核实素材分类';return out,result
    data=json.loads(authority.read_text('utf-8-sig'))
    eligible=[]
    for item in data.get('items',[]):
        path=Path(item.get('file',''))
        if item.get('manual_disabled') or not item.get('production_eligible') or item.get('classification') not in ('轻叮','短敲击','空气过渡'):
            continue
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=item.get('sha256'):
            raise ValueError('特效音文件与核实记录不一致')
        eligible.append((item,path))
    if not eligible:
        result['reason']='无已核实的合适音效';return out,result
    # Only actual shot frame boundaries are used here; no guessed word timestamps.
    shots=req['shots']
    points=[(0,'标题')]+[(int(x['first']),'换场') for i,x in enumerate(shots[1:],1)
        if int(x['last'])-int(x['first'])>=50 and int(shots[i-1]['last'])-int(shots[i-1]['first'])>=50
        and x.get('original_sha256',x.get('sha256'))!=shots[i-1].get('original_sha256',shots[i-1].get('sha256'))]
    points += [(int(x['frame']),'实测词时标:'+str(x['text'])) for x in req.get('sound_effects_word_cues',[]) if isinstance(x.get('frame'),int) and str(x.get('text','')) in str(req.get('source_text',''))]
    def desired(reason):return '空气过渡' if reason=='换场' else ('轻叮' if reason=='标题' else '短敲击')
    types={x[0]['classification'] for x in eligible}
    points=[x for x in points if desired(x[1]) in types]
    points=sorted(set(points)); selected=[]; planned={}
    # Spread candidates across the programme before applying minimum spacing.
    for target in np.linspace(0,max(0,n//(RATE//25)-25),6):
        choices=[x for x in points if all(abs(x[0]-q[0])>=100 for q in selected)
                 and planned.get(desired(x[1]),0)<2*sum(y[0]['classification']==desired(x[1]) for y in eligible)]
        if not choices:break
        pick=min(choices,key=lambda x:abs(x[0]-target));selected.append(pick)
        planned[desired(pick[1])]=planned.get(desired(pick[1]),0)+1
    points=sorted(selected)
    used={}; last=-1000000
    identity=hashlib.sha256((str(req.get('source_text',''))+'|'+str(req.get('title',''))+'|'+str(stage)).encode('utf8')).hexdigest()
    recent=actual_history[-24:]+[r[0] for r in db.execute('SELECT sha FROM reservations WHERE identity<>? ORDER BY id DESC LIMIT 24',(identity,))]
    previous=[r[0] for r in db.execute('SELECT sha FROM reservations WHERE identity=? ORDER BY id',(identity,))]
    for frame,reason in points:
        if frame-last<100 or frame>=n//(RATE//25)-25:continue
        candidates=[x for x in eligible if used.get(x[1].name,0)<2]
        if not candidates:break
        preferred=desired(reason)
        matching=[x for x in candidates if x[0]['classification']==preferred]
        if not matching:continue
        candidates=matching
        index=len(result['events']); prior=previous[index] if index<len(previous) else None
        item,path=min(candidates,key=lambda x:(0 if x[0]['sha256']==prior else 1, recent.count(x[0]['sha256']),used.get(x[1].name,0),x[1].name))
        raw=subprocess.check_output([str(FF),'-v','error','-i',str(path),'-ac','2','-ar',str(RATE),'-f','f32le','-'])
        clip=np.frombuffer(raw,'<f4').reshape(-1,2).astype(float)
        onset=max(0,round(float(item.get('onset_seconds') or 0)*RATE));clip=clip[onset:]
        limit=min(len(clip),round(1.5*RATE),n-frame*(RATE//25))
        if limit<480:continue
        clip=clip[:limit].copy()
        if limit<len(np.frombuffer(raw,'<f4').reshape(-1,2))-onset:
            fade=min(round(.12*RATE),len(clip));clip[-fade:]*=np.linspace(1,0,fade)[:,None]
        edge=min(240,len(clip)//2)
        clip[:edge]*=np.linspace(0,1,edge)[:,None]
        clip[-edge:]*=np.linspace(1,0,edge)[:,None]
        at=frame*(RATE//25); reference=voice[at:at+len(clip)]
        vr=np.sqrt(np.mean(reference**2)); er=np.sqrt(np.mean(clip**2))
        if er<1e-8:continue
        # Peak-restrained and at least 9 dB under local speech RMS.
        scale=min(max(vr,.01)*10**(-9/20)/er, .1/max(np.max(np.abs(clip)),1e-9))
        clip*=scale
        # Work on the absolute 100 ms QC grid, with a single event gain so
        # source identity and AAC verification remain meaningful.
        clip,grid_factor=limit_effect_event(clip,voice,at)
        scale*=grid_factor
        # An event reduced below this level cannot be reliably recovered from
        # the AAC foreground; omit it rather than claim an inaudible effect.
        if float(np.sqrt(np.mean(clip**2))) < .008:
            continue
        out[at:at+len(clip)] += clip
        result['events'].append({'file':str(path),'sha256':item['sha256'],'classification':item['classification'],'frame':frame,'reason':reason,'source_onset_seconds':onset/RATE,'duration_seconds':len(clip)/RATE,'gain':scale,'target_peak_dbfs':-20,'edge_fade_ms':5})
        used[path.name]=used.get(path.name,0)+1;last=frame
        if len(result['events'])>=6:break
    db.execute('DELETE FROM reservations WHERE identity=?',(identity,))
    db.executemany('INSERT INTO reservations(identity,sha,created) VALUES (?,?,?)',[(identity,x['sha256'],time.time()) for x in result['events']])
    return out,result

def legacy_new_master(stage,voice,music,talking,rule,master):
    """Shared master and settings for legacy new-film scripts; archives bypass this."""
    import os,sqlite3,sys
    from contextlib import closing
    sys.path.insert(0,'F:/codex/矩阵制片/content')
    from store import sound_effects_enabled,DATA
    enabled=sound_effects_enabled()
    db=Path(os.environ.get('MIXCUT_CONTENT_DATA') or DATA)/'content.sqlite3'; bgm=True
    if db.is_file():
        with closing(sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True)) as conn:
            row=conn.execute('SELECT bgm_enabled FROM production_options WHERE id=1').fetchone()
            bgm=row is None or bool(row[0])
    rows=json.loads((Path(stage)/'cutplan.json').read_text(encoding='utf-8-sig'))
    shots=[{'first':int(x['first']),'last':int(x['last']),'sha256':x['key']} for x in rows]
    req={'shots':shots,'source_text':''}
    effects,record=make_effects(stage,req,voice,enabled)
    if not bgm:music=np.zeros_like(music)
    np.savez_compressed(Path(stage)/'effects-ab-input.npz',voice=voice,music=music,talking=talking,effects=effects)
    result=master(stage,voice,music,talking,rule,effects=effects)
    result.update(sound_effects=record,bgm_enabled=bgm,narration_master=str(Path(stage)/'narration.wav'))
    (Path(stage)/'sound-effects.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf8')
    return result

def prepare_new_music(stage,recipe,library,topic,identity):
    """Reserve the same current library and identity policy as MixCut."""
    import sys
    from contextlib import closing
    sys.path.insert(0,'F:/codex/矩阵制片/content')
    from store import connect
    from music_rotation import reserve_music,music_selection_details
    with closing(connect()) as db:
        row=db.execute('SELECT bgm_enabled FROM production_options WHERE id=1').fetchone()
        enabled=row is None or bool(row[0])
        if enabled:
            path=reserve_music(db,identity,topic=topic,allow_supplement=False)
            detail=music_selection_details(db,identity)
        else:
            from scipy.io import wavfile
            rate,voice=wavfile.read(Path(stage)/'narration.wav')
            if rate!=RATE:raise ValueError('人声采样率不符')
            path=Path(stage)/'silent-music.wav';wavfile.write(path,RATE,np.zeros((max(len(voice),RATE*2),2),dtype=np.int16));detail=None
    updated=dict(recipe,music=path.name,music_in=0,bpm=(detail or {}).get('bpm_estimate'))
    media=[item for item in library['media'] if item.get('kind')!='audio' or Path(item['path']).name!=path.name]
    media.append({'kind':'audio','path':str(path)})
    return updated,dict(library,media=media),detail

def verify_legacy_effects(stage,decoded):
    """Independently fit delivered AAC to saved stems and check each source event."""
    from scipy.io import wavfile
    stage=Path(stage);record=json.loads((stage/'sound-effects.json').read_text(encoding='utf8'))
    def read(name):
        rate,a=wavfile.read(stage/name)
        if rate!=RATE or a.dtype!=np.int16:raise ValueError('音频分轨格式错误')
        a=a.astype(float)/32768
        return np.repeat(a[:,None],2,axis=1) if a.ndim==1 else a
    v,m,e,mix=[read(x) for x in ('voice-master.wav','music-master.wav','effects-master.wav','mix.wav')]
    n=min(map(len,(v,m,e,mix,decoded)));v,m,e,mix,decoded=(x[:n] for x in (v,m,e,mix,decoded))
    rms=lambda x:float(np.sqrt(np.mean(x*x)))
    if rms(mix-v-m-e)>max(1e-4,rms(mix)*.01):raise ValueError('母带三分轨不匹配')
    events=record['events'];mask=np.zeros(n,dtype=bool)
    if len(events)>6 or any(b['frame']-a['frame']<100 for a,b in zip(events,events[1:])):raise ValueError('音效数量或间隔无效')
    if any(sum(x['sha256']==event['sha256'] for x in events)>2 for event in events):raise ValueError('音效素材超过两次')
    if not record['enabled'] and (events or rms(e)>1e-7):raise ValueError('音效关闭时不为零')
    if bool(events)!=(rms(e)>1e-7):raise ValueError('音效事件与分轨不符')
    columns=[v.ravel()];
    if rms(m)>1e-7:columns.append(m.ravel())
    if rms(e)>1e-7:columns.append(e.ravel())
    X=np.column_stack(columns);coefs,_,rank,_=np.linalg.lstsq(X,decoded.ravel(),rcond=None)
    if rank<len(columns) or rms(decoded.ravel()-X@coefs)>rms(decoded)*.1:raise ValueError('最终AAC与分轨不一致')
    for event in events:
        path=Path(event['file'])
        if hashlib.sha256(path.read_bytes()).hexdigest()!=event['sha256']:raise ValueError('音效来源已变')
        lo=event['frame']*1920;hi=min(n,lo+round(event['duration_seconds']*RATE));mask[lo:hi]=True
        raw=subprocess.check_output([str(FF),'-v','error','-i',str(path),'-ac','2','-ar',str(RATE),'-f','f32le','-'])
        src=np.frombuffer(raw,'<f4').reshape(-1,2);off=round(event['source_onset_seconds']*RATE);length=min(hi-lo,len(src)-off)
        if length<480 or np.corrcoef(e[lo:lo+length].ravel(),src[off:off+length].ravel())[0,1]<.8:raise ValueError('音效源内容或时序不符')
        reconstructed=decoded[lo:hi]-coefs[0]*v[lo:hi]-(coefs[1]*m[lo:hi] if len(columns)==3 else 0)
        if np.corrcoef(e[lo:hi].ravel(),reconstructed.ravel())[0,1]<.65:raise ValueError('最终AAC缺少音效')
    if (~mask).any() and rms(e[~mask])>1e-6:raise ValueError('声明范围外有音效')
    for i in range(0,n-4799,4800):
        vr=rms(v[i:i+4800]);er=rms(e[i:i+4800])
        if vr>.005 and er>1e-5 and 20*np.log10(vr/er)<6:raise ValueError('音效说话段过响')
    return {'passed':True,'count':len(events),'enabled':record['enabled'],'component_gains':coefs.tolist()}

def make_ab(stage, video, output_dir, rule, *, use_existing_master=False):
    """Remaster both variants from the same saved voice, music, and video packets.

    This writes review artifacts only; final publication still requires independent QC.
    """
    from promo_balance import master_stems
    stage=Path(stage);video=Path(video); output_dir=Path(output_dir);output_dir.mkdir(parents=True,exist_ok=True)
    with np.load(stage/'effects-ab-input.npz') as src:
        voice=src['voice'];music=src['music'];talking=src['talking'];effects=src['effects']
    if not np.any(effects):raise ValueError('当前工程没有核实可用的特效音，不能生成伪 A/B')
    result={'shared_input':{'voice_pcm_sha256':hashlib.sha256(voice.tobytes()).hexdigest(),
                            'music_pcm_sha256':hashlib.sha256(music.tobytes()).hexdigest(),
                            'input_archive_sha256':hashlib.sha256((stage/'effects-ab-input.npz').read_bytes()).hexdigest(),
                            'video_file_sha256':hashlib.sha256(video.read_bytes()).hexdigest()}}
    variants=[('无特效',np.zeros_like(effects))]
    if use_existing_master:
        receipt=json.loads((stage/'delivery.json').read_text('utf-8-sig'))
        if (receipt['sha256']!=result['shared_input']['video_file_sha256'] or
                not receipt['audio'].get('sound_effects',{}).get('events')):
            raise ValueError('待对照的原版与工程特效音交付凭证不符')
        result['有特效']={'file':str(video),'sha256':receipt['sha256'],'master':receipt['audio']}
    else:
        variants.insert(0,('有特效',effects))
    for name,effect in variants:
        dest=output_dir/(name+'.mp4');master_dir=output_dir/(name+'-母带')
        balance=master_stems(master_dir,voice,music,talking,rule,effects=effect)
        subprocess.run([str(FF),'-nostdin','-v','error','-y','-i',str(video),'-i',str(master_dir/'mix.wav'),'-map','0:v:0','-map','1:a:0','-c:v','copy','-c:a','aac','-b:a','224k','-ar','48000','-ac','2','-movflags','+faststart',str(dest)],check=True)
        result[name]={'file':str(dest),'sha256':hashlib.sha256(dest.read_bytes()).hexdigest(),'master':balance}
    (output_dir/'A-B记录.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    return result
