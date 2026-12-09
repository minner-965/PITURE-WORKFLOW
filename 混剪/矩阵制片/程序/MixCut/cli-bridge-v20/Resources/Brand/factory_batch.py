"""Production bridge to the portable WHFactory renderer for approved batches."""
import csv,hashlib,io,json,os,subprocess,sys,wave
from pathlib import Path
from batches import check_batch,check_titles,export_files
from scripts import combo_drafts
from store import DATA,atomic,sha,load_ref,settings
from model import progress
from render import voice_lines

from factory_auto import root as factory_home
ALT=Path(os.environ.get('MIXCUT_VOICE_ALTERNATIVES',str(DATA/'语音候选索引.json')))

def pcm(path):
    with wave.open(str(path),'rb') as wav:
        if (wav.getnchannels(),wav.getsampwidth(),wav.getframerate())!=(1,2,24000): raise ValueError('旁白必须为24k单声道PCM')
        return wav.readframes(wav.getnframes())

def validate_requests(ref,cfg,requests,indices=None):
    batch,drafts=check_batch(ref,cfg);check_titles(batch,cfg,drafts)
    indices=list(range(len(batch['rows']))) if indices is None else list(indices)
    if not isinstance(requests,list) or len(requests)!=len(indices): raise ValueError('现场请求数量与批次不符')
    alternatives={}
    if ALT.is_file():
        for x in json.loads(ALT.read_text('utf8')):
            file=Path(x['file'])
            if file.is_file() and sha(file)==x['sha256']: alternatives[(x['voice'],x['expected'])]=file
    for row,req in zip((batch['rows'][i] for i in indices),requests):
        actual=combo_drafts(row['keys'],drafts,row.get('ending_variant'));lines=[line for k in row['keys'] for line in voice_lines(actual[k]['text'])]
        if req['title']!=row['title'] or [x['text'] for x in req['subtitles']]!=lines: raise ValueError('现场标题或字幕与已审正文不一致')
        from voice_timeline import join
        settings=json.loads((factory_home()/'project/work/wanwuhui_1125/制作规则.json').read_text('utf-8-sig'))
        pacing=settings['zhenzhen_production']['pacing'];groups=[]
        from store import fingerprint
        for key in row['keys']:
            group=[]
            for text in voice_lines(actual[key]['text']):
                cached=DATA/'voice-cache'/(fingerprint(['cosyvoice-q8-v1',row['voice'],text])+'.wav')
                source=alternatives.get((row['voice'],text)) or cached
                if not source.is_file():raise ValueError('缺少已审同文同音色旁白：'+text)
                group.append(pcm(source))
            groups.append(group)
        expected,_,_=join(groups,lead=float(pacing['lead_seconds']),tail=float(pacing['tail_seconds']),target=float(pacing['pause_review']['targets']['sentence']))
        if pcm(req['narration'])!=expected:raise ValueError('现场旁白与已审同文同音色缓存或自然停顿不一致')
    return batch,drafts

def render_factory_batch(db,ref,cfg,preview_index=None):
    from factory_auto import make_requests,validate_snapshot
    snapshot=ref['batch'].get('factory_plan_snapshot')
    if snapshot:
        validate_snapshot(db,ref,cfg,snapshot)
        requests=snapshot if preview_index is None else [snapshot[preview_index]]
    else:
        requests=make_requests(db,ref,cfg,preview_index)
    indices=None if preview_index is None else [preview_index]
    batch,drafts=validate_requests(ref,cfg,requests,indices)
    request_map={i:r for i,r in zip(range(len(requests)) if indices is None else indices,requests)}
    folder=export_files(ref,cfg); selected=list(enumerate(batch['rows']))
    if preview_index is not None:
        if not 0<=preview_index<len(selected):raise ValueError('试片序号无效')
        selected=[selected[preview_index]];folder=folder/'试片';folder.mkdir(exist_ok=True)
    films=[]
    for i,row in selected:
        progress(f'现场工厂引擎制作第 {i+1}/{len(batch["rows"])} 条')
        name=f"{i+1:02}_{'-'.join(row['keys'])}_{row['voice']}.mp4";dest=folder/name
        from factory_title import restore_auto_lines
        request=dict(restore_auto_lines(request_map[i]),output_file=str(dest));request_path=folder/f'{i+1:02}-现场请求.json';atomic(request_path,json.dumps(request,ensure_ascii=False,indent=2))
        ROOT=factory_home()
        command=[str(ROOT/'runtime/python/python.exe'),'-B','-u','-X','utf8',str(ROOT/'project/work/migration_factory/runtime/run.py'),'--python',str(ROOT/'project/work/wanwuhui_1125/mixcut_adapter.py'),'--request',str(request_path)]
        process=subprocess.run(command,stdout=subprocess.PIPE,stderr=subprocess.PIPE,encoding='utf8',errors='replace')
        result=None
        for line in process.stdout.splitlines():
            try:value=json.loads(line)
            except ValueError:continue
            if value.get('type')=='result':result=value
            elif value.get('type')=='error':raise ValueError('现场引擎：'+value.get('message',''))
        if process.returncode or not result:raise ValueError('现场引擎失败：'+process.stderr[-1000:])
        manifest=json.loads(Path(result['manifest']).read_text('utf8'));digest=sha(dest)
        if digest!=result['sha256'] or digest!=manifest['sha256']:raise ValueError('现场成片 SHA 不一致')
        shots=[dict(id=s['key'],file=s['source'],sha=s['key'],start=s['trim'],length=s['frames']/25,source_duration=s['motion'],source_sha=s.get('original_sha256',s['key']),source_offset=s.get('original_offset',0),label=request['shots'][j].get('label','')) for j,s in enumerate(manifest['shots'])]
        atomic(dest.with_suffix('.json'),json.dumps({'sha256':digest,'seconds':manifest['frames']/25,'shots':shots,'factory_manifest':result['manifest'],'engine':'WHFactory'},ensure_ascii=False,indent=2))
        films.append((i,dest,digest))
    if preview_index is not None:return films[0][1]
    csv_path=folder/'manifest.csv'
    with csv_path.open(encoding='utf-8-sig',newline='') as stream: manifest_rows=list(csv.reader(stream))
    if len(manifest_rows)!=len(films)+1: raise ValueError('批次清单行数不符')
    for i,file,_ in films:
        side=json.loads(file.with_suffix('.json').read_text('utf8'))
        manifest_rows[i+1][8]='；'.join(f"{shot['file']} [{shot['start']:.3f}-{shot['start']+shot['source_duration']:.3f}] SHA256:{shot['sha']}" for shot in side['shots'])
    buffer=io.StringIO(newline=''); writer=csv.writer(buffer);writer.writerows(manifest_rows)
    atomic(csv_path,buffer.getvalue(),encoding='utf-8-sig')
    with db:
        db.execute('BEGIN IMMEDIATE');live=load_ref(db,ref['id'])
        if live['rev']!=ref['rev']:raise ValueError('批次已变更，请重新制作')
        validate_requests(live,settings(db),requests)
        atomic(folder/'成片验收.json',json.dumps({'ref_id':ref['id'],'rev':ref['rev'],'batch_id':batch['id'],'engine':'WHFactory','films':[{'index':i,'file':f.name,'sha256':h} for i,f,h in films]},ensure_ascii=False,indent=2))
    return folder
