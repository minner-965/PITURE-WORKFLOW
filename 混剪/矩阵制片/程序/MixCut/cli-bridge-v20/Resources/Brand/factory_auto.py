"""Build approved factory requests automatically from current real project data."""
from contextlib import ExitStack
import concurrent.futures, json, math, os, subprocess, wave
from pathlib import Path
from scripts import combo_drafts
from store import DATA, fingerprint, sha
from factory_planner import plan, missing_visuals, FootageShortage


def root():
    """Find the portable factory project from configuration or the workspace tree."""
    explicit=os.environ.get('MIXCUT_FACTORY_HOME') or os.environ.get('WANWUHUI_BUNDLE')
    candidates=[Path(explicit)] if explicit else []
    for anchor in (Path(__file__).resolve(),DATA.resolve(),Path.cwd().resolve()):
        for parent in anchor.parents:
            candidates.extend((parent/'WHFactory',parent/'万物荟/WWHP/factory'))
    for candidate in candidates:
        if (candidate/'project/work/migration_factory/runtime/run.py').is_file() and (candidate/'runtime/python/python.exe').is_file():return candidate
    raise ValueError('找不到现场工厂引擎；请设置 MIXCUT_FACTORY_HOME')

def voice_alternatives():
    path=Path(os.environ.get('MIXCUT_VOICE_ALTERNATIVES',str(DATA/'语音候选索引.json')))
    if not path.is_file():return {}
    result={}
    for item in json.loads(path.read_text('utf8')):
        file=Path(item['file'])
        if file.is_file() and sha(file)==item['sha256']:result[(item['voice'],item['expected'])]=file
    return result

def clamp_to_decodable_frames(candidates):
    """Use decoded video PTS, not audio/container duration, as an upper bound."""
    from store import atomic
    cache_file=DATA/'食品视频帧边界缓存.json'
    cache=json.loads(cache_file.read_text('utf8')) if cache_file.is_file() else {}
    unique={x['sha256']:x['file'] for x in candidates};missing=[(sha,path) for sha,path in unique.items() if sha not in cache]
    ffprobe=root()/'runtime/MixCut/bin/ffprobe.exe'
    def inspect(item):
        digest,path=item
        proc=subprocess.run([str(ffprobe),'-v','error','-select_streams','v:0','-show_entries','stream=start_time:frame=best_effort_timestamp_time','-of','json',path],capture_output=True,encoding='utf8')
        if proc.returncode:raise ValueError('无法解码素材视频帧：'+path)
        data=json.loads(proc.stdout);frames=[float(x['best_effort_timestamp_time']) for x in data.get('frames',[]) if 'best_effort_timestamp_time' in x]
        if len(frames)<2:raise ValueError('素材没有足够可解码视频帧：'+path)
        start=float(data['streams'][0].get('start_time',frames[0]) or 0)
        return digest,{'safe_end':max(0.,frames[-1]-start),'frames':len(frames)}
    if missing:
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            for digest,bound in pool.map(inspect,missing):cache[digest]=bound
        atomic(cache_file,json.dumps(cache,ensure_ascii=False,indent=2))
    result=[]
    for item in candidates:
        end=min(float(item['end']),float(cache[item['sha256']]['safe_end']))
        if end>float(item['start']):result.append({**item,'end':end})
    return result


def make_requests(db,ref,cfg,preview_index=None):
    from batches import check_batch,check_titles
    from render import Speech,voice_lines
    batch,drafts=check_batch(ref,cfg);check_titles(batch,cfg,drafts)
    allrows=list(enumerate(batch['rows']))
    if preview_index is not None and not 0<=preview_index<len(allrows):raise ValueError('试片序号无效')
    rows=[allrows[preview_index]] if preview_index is not None else allrows
    jobs=[]
    for i,row in rows:
        actual=combo_drafts(row['keys'],drafts,row.get('ending_variant'));parts=[voice_lines(actual[k]['text']) for k in row['keys']];lines=[line for group in parts for line in group]
        jobs.append({'row_index':i,'row':row,'lines':lines,'group_sizes':[len(group) for group in parts],'ending_line':sum(len(group) for group in parts[:-1]),'cues':[{'text':x} for x in lines]})
    gaps=missing_visuals(jobs)
    if gaps:
        detail='；'.join(f"第{rows[g['film']-1][0]+1}条：{g['text']}" for g in gaps)
        raise ValueError('食品素材范围不涵盖包装主体，需先修改并复审正文：'+detail)
    registry=Path(os.environ.get('MIXCUT_FOOD_MATERIAL_INDEX',str(DATA/'食品生产素材内容核查.json')))
    if not registry.is_file():
        from store import atomic
        atomic(registry,json.dumps({'version':1,'items':[]},ensure_ascii=False))
    candidates=json.loads(registry.read_text('utf8'))['items']
    candidates=[x for x in candidates if Path(x['file']).is_file() and sha(Path(x['file']))==x['sha256']]
    candidates=clamp_to_decodable_frames(candidates)
    settings=json.loads((root()/'project/work/wanwuhui_1125/制作规则.json').read_text('utf-8-sig'))
    track=next(iter(settings['music']['approved_library_tracks'].values()))
    roots=[Path(x) for x in settings['media_roots']];matches=[p for base in roots if base.exists() for p in base.rglob(track)]
    if not matches:raise ValueError('找不到现场规则已认可的配乐')
    bgm=matches[0];stage=DATA/'现场计划'/fingerprint([ref['id'],ref['rev'],preview_index]);stage.mkdir(parents=True,exist_ok=True)
    alternatives=voice_alternatives()
    from voice_timeline import pcm,join,write
    pacing=settings['zhenzhen_production']['pacing']
    lead=float(pacing['lead_seconds']);tail=float(pacing['tail_seconds']);target=float(pacing['pause_review']['targets']['sentence'])
    with ExitStack() as stack:
        speaker=Speech(stack)
        for job in jobs:
            groups=[];files=[];at=0
            for size in job['group_sizes']:
                group=[]
                for text in job['lines'][at:at+size]:
                    file=alternatives.get((job['row']['voice'],text)) or speaker.record(job['row']['voice'],text)
                    group.append(pcm(file));files.append({'text':text,'file':str(file),'sha256':sha(file)})
                groups.append(group);at+=size
            raw,starts,gaps=join(groups,lead=lead,tail=tail,target=target)
            total=math.ceil(len(raw)/2/24000*25);bounds=[0,*[round(x/24000*25) for x in starts[1:]],total]
            if any(b<=a for a,b in zip(bounds,bounds[1:])):raise ValueError('旁白过短无法对齐字幕')
            cues=[{'text':text,'first':a,'last':b} for text,a,b in zip(job['lines'],bounds,bounds[1:])]
            voice=stage/f"{job['row_index']+1:02}-旁白.wav";write(voice,raw)
            (stage/f"{job['row_index']+1:02}-旁白来源.json").write_text(json.dumps({'parts':files,'gaps':gaps,'lead':lead,'tail':tail,'sha256':sha(voice)},ensure_ascii=False,indent=2),encoding='utf8')
            job.update(cues=cues,frames=total,narration=str(voice),own_only_after=cues[job['ending_line']]['first'])
    # Identified real title crops are fixed evidence, not substitute production footage.
    from matching import catalog
    items=list(catalog(db,cfg).values())
    for job in jobs:
        events=[]; all_text=''.join(c['text'] for c in job['cues'])
        labels=[('香港产地来源证','香港产地来源证'),('自由销售证','自由销售证')]
        labels.append(('食物检查证书' if '食物检查证书' in all_text else '产品检查证书','食物检查证书'))
        cue_matches={}
        for phrase,identifier in labels:
            cue=next((c for c in job['cues'] if phrase in c['text']),None)
            if cue is None:continue
            match=next((x for x in items if identifier in x['file'] and '真实抬头' in x['file']),None)
            if match is None:raise ValueError('缺少已核实的证书标题：'+phrase)
            cue_matches.setdefault(cue['first'],[]).append((cue['text'].find(phrase),cue,match,phrase))
        for entries in cue_matches.values():
            entries.sort(key=lambda x:x[0]);cue=entries[0][1];cursor=cue['first']
            for index,(_,_,match,phrase) in enumerate(entries):
                remaining=len(entries)-index; length=min((cue['last']-cursor)//remaining,75,math.floor((match['end']-match['start'])*25))
                if length<25:raise ValueError('证书标题画面过短：'+phrase)
                events.append({'file':match['file'],'sha256':match['sha'],'start':match['start'],
                               'end':match['start']+length/25,'first':cursor,'last':cursor+length,
                               'label':'资料抬头局部'});cursor+=length
        job['events']=events
    reserved=[]
    reserved_index=Path(os.environ.get('MIXCUT_FACTORY_RESERVED_INDEX',str(DATA/'工厂避重成片.json')))
    if reserved_index.is_file():
        for item in json.loads(reserved_index.read_text('utf8'))['items']:
            film=Path(item['file']); evidence=Path(item['manifest'])
            if not film.is_file() or not evidence.is_file() or sha(film)!=item['sha256']:raise ValueError('避重成片或指纹已变化，请重新核验')
            data=json.loads(evidence.read_text('utf8'))
            if data.get('sha256')!=item['sha256']:raise ValueError('避重成片与分镜证据不一致')
            reserved.extend(data['shots'])
    # Bounded, evidence-preserving online supplementation; each attempt
    # replans after re-reading the shared index even when accepted is empty.
    from model import progress
    history=[];seen=set(); last_owned_signature=None
    def read_candidates():
        values=json.loads(registry.read_text('utf8'))['items']
        return clamp_to_decodable_frames([x for x in values if Path(x['file']).is_file() and sha(Path(x['file']))==x['sha256']])
    def queries(cue):
        if '软糖' in cue:return ['跨境营养软糖 工厂 成型 检验','保健食品软糖 生产 留样','食品软糖 车间 实拍']
        if any(x in cue for x in ('取样','检测','样本','留样')):return ['跨境食品 工厂 取样 检测','保健食品 原料 检验 实拍','食品工厂 检验 留样']
        if any(x in cue for x in ('混料','混合','配料','原料')):return ['跨境食品 原料 配料 混料','保健食品工厂 混料 原料 实拍','营养食品 原料 称量 混合']
        return ['跨境保健食品 生产车间 实拍','食品工厂 加工 生产 检验','跨境食品工厂 洁净生产']
    for attempt in range(4):
        try:
            shots=plan(jobs,candidates,reserved=reserved)
            if history:
                history.append({'stage':'replan','status':'success'})
                (stage/'补镜重规划记录.json').write_text(json.dumps(history,ensure_ascii=False,indent=2),encoding='utf8')
            break
        except FootageShortage as error:
            entry={'stage':'shortage','film':error.film,'cue':error.cue,'seconds':error.seconds,'owned_only':error.owned_only}
            history.append(entry)
            candidates=read_candidates()
            signature={(x.get('sha256'),x.get('original_sha256'),x.get('original_offset')) for x in candidates}
            if error.owned_only:
                if signature!=last_owned_signature:
                    last_owned_signature=signature
                    continue
                history.append({'stage':'replan','status':'owned_shortage'})
                (stage/'补镜重规划记录.json').write_text(json.dumps(history,ensure_ascii=False,indent=2),encoding='utf8')
                raise ValueError(str(error)+'；同类网络工厂不能冒充本厂，请补充已核本厂实拍')
            if os.environ.get('MIXCUT_DISABLE_AUTO_REPLENISH')=='1' or attempt==3:
                (stage/'补镜重规划记录.json').write_text(json.dumps(history,ensure_ascii=False,indent=2),encoding='utf8')
                raise
            keyword=queries(error.cue)[attempt%3]
            progress('食品生产素材不足，正在按实际缺口搜索并逐镜核验：'+keyword)
            from factory_replenish import replenish
            report=replenish([keyword],limit=3,exclude_source_ids=sorted(seen))
            for search in report.get('searches',[]):seen.update(str(x) for x in search.get('source_ids',[]))
            for item in report.get('downloads',[]):seen.add(str(item.get('url','')).rstrip('/').split('/')[-1])
            history.append({'stage':'replenish','keyword':keyword,'result':report})
            candidates=read_candidates()
            (stage/'补镜重规划记录.json').write_text(json.dumps(history,ensure_ascii=False,indent=2),encoding='utf8')
    else:
        raise ValueError('食品生产素材仍不足，请补充已核实镜头')
    requests=[]
    for job,cut in zip(jobs,shots):
        from factory_title import title_lines
        title=job['row']['title'];lines=title_lines(title)
        requests.append({'version':1,'title':title,'title_lines':lines,'focus':lines[-1][-2:],'output_file':str(stage/'pending.mp4'),
                         'narration':job['narration'],'bgm':str(bgm),'subtitles':job['cues'],'shots':cut})
    return requests


def validate_snapshot(db,ref,cfg,requests):
    """Fail closed if an approved onsite plan no longer matches verified sources."""
    from collections import defaultdict
    from factory_planner import eligible
    from matching import catalog,excluded_factory_media
    from render import voice_lines
    batch=ref['batch'];drafts={x['id']:x for x in ref['drafts']}
    if len(requests)!=len(batch['rows']):raise ValueError('现场计划数量已变化')
    registry=Path(os.environ.get('MIXCUT_FOOD_MATERIAL_INDEX',str(DATA/'食品生产素材内容核查.json')))
    items=json.loads(registry.read_text('utf8'))['items'];approved={x['sha256']:x for x in items if eligible(x)}
    certs={x['sha'] for x in catalog(db,cfg).values() if '真实抬头' in x['file']}
    used=defaultdict(list)
    reserved_index=Path(os.environ.get('MIXCUT_FACTORY_RESERVED_INDEX',str(DATA/'工厂避重成片.json')))
    if reserved_index.is_file():
        for item in json.loads(reserved_index.read_text('utf8'))['items']:
            film=Path(item['file']);proof=Path(item['manifest'])
            if not film.is_file() or sha(film)!=item['sha256'] or not proof.is_file():raise ValueError('避重成片已变化')
            data=json.loads(proof.read_text('utf8'))
            if data.get('sha256')!=item['sha256']:raise ValueError('避重成片证据不一致')
            for shot in data['shots']:
                key=shot.get('original_sha256') or shot['key'];start=shot['trim']+shot.get('original_offset',0);used[key].append((start,start+shot['motion']))
    for row,req in zip(batch['rows'],requests):
        actual=combo_drafts(row['keys'],drafts,row.get('ending_variant'));end_line=sum(len(voice_lines(actual[k]['text'])) for k in row['keys'][:-1]);ending=req['subtitles'][end_line]['first'];local=set();cursor=0
        for shot in req['shots']:
            digest=shot['sha256'];file=Path(shot['file']);fixed=shot.get('label')=='资料抬头局部' and digest in certs
            if not file.is_file() or sha(file)!=digest:raise ValueError('现场素材身份已变化：'+str(file))
            if shot['first']!=cursor or shot['last']<=cursor:raise ValueError('现场镜头时间不连续')
            cursor=shot['last']
            if digest in local:raise ValueError('同一成片重复使用镜头文件')
            local.add(digest)
            if fixed:continue
            item=approved.get(digest)
            if not item or Path(item['file']).resolve()!=file.resolve():raise ValueError('素材不在当前已核食品生产索引')
            parent=item.get('original_sha256') or digest;offset=float(item.get('original_offset',0))
            if shot.get('original_sha256',digest)!=parent or abs(float(shot.get('original_offset',0))-offset)>.001:raise ValueError('素材父源身份或偏移已变化')
            if shot['start']<item['start']-.001 or shot['end']>item['end']+.001:raise ValueError('素材超出已核范围')
            if excluded_factory_media(file,digest) or excluded_factory_media(file,parent):raise ValueError('素材已被食品范围排除')
            if '自有' not in item.get('category',''):
                if not shot.get('label','').startswith('同类'):raise ValueError('同类食品参考未标注来源')
                if shot['last']>ending:raise ValueError('同类参考不可作为本厂归属结尾')
            start=shot['start']+offset;end=shot['end']+offset
            if any(min(end,b)-max(start,a)>.001 for a,b in used[parent]):raise ValueError('现场计划与既有成片或批次源时间重复')
            used[parent].append((start,end))
        if cursor!=req['subtitles'][-1]['last']:raise ValueError('现场画面与口播时长不一致')
    return True
