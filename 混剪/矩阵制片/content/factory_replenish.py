"""Search, download and visually vet real food-production footage for the factory library."""
from runtime_paths import path as runtime_path
import importlib.util, json, math, os, re, shutil, sqlite3, subprocess, sys, threading, time, uuid
from contextlib import ExitStack, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from store import ROOT, DATA, BIN, connect, settings, sha
from downloads import fetch, profile
from matching import EXCLUDED_REFERENCE_IDS, excluded_factory_media, excluded_factory_shot
from model import Model
from factory_product_scope import MIN_SHOT_SECONDS

WORKSPACE = Path(os.environ.get('MIXCUT_MATRIX_WORKSPACE', str(ROOT)))
_WORKSPACE_PROTOTYPES = WORKSPACE / 'WHFactory/project/work/mixcut-windows-main/tools/content-prototypes'
PROTOTYPES = _WORKSPACE_PROTOTYPES if _WORKSPACE_PROTOTYPES.is_dir() else Path(__file__).resolve().parent / 'content_prototypes'
NETWORK = Path(os.environ.get('MIXCUT_CONTENT_NETWORK_SHOTS', str(runtime_path('media_library') / '网络素材（抖音）')))
ARCHIVE = Path(os.environ.get('MIXCUT_CONTENT_ORIGINAL_ARCHIVE', str(runtime_path('archive'))))
@contextmanager
def _registration_lock():
    """Serialize short read/merge/write commits across desktop and CLI processes."""
    DATA.mkdir(parents=True,exist_ok=True)
    lock=(DATA/'.食品素材登记.lock').open('a+b'); acquired=False
    try:
        if os.name=='nt':
            import msvcrt
            lock.seek(0);lock.write(b'0');lock.flush();deadline=time.monotonic()+60
            while True:
                try:lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1);acquired=True;break
                except OSError:
                    if time.monotonic()>=deadline:raise TimeoutError('食品素材登记正忙，请稍后重试')
                    time.sleep(.1)
        else:
            import fcntl
            fcntl.flock(lock,fcntl.LOCK_EX);acquired=True
        yield
    finally:
        if acquired and os.name=='nt':
            lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)
        elif acquired:fcntl.flock(lock,fcntl.LOCK_UN)
        lock.close()

def _search_module():
    spec=importlib.util.spec_from_file_location('mixcut_keyword_fetch',PROTOTYPES/'keyword_fetch.py')
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);return mod


def _keywords(query):
    """Use concise process terms; retain the full query for visual verification."""
    text = re.sub(r'\s+', ' ', str(query)).strip()
    groups = ((('软胶囊','压丸','胶皮'),('软胶囊生产车间','软胶囊生产线')),
              (('硬胶囊',),('硬胶囊生产线','硬胶囊生产车间')),
              (('胶囊',),('胶囊生产线',)),
              (('粉剂','粉料','粉末','复配粉','这包粉','一种粉','混料','混粉'),('粉剂生产线','粉剂生产车间')),
              (('压片','片剂'),('片剂生产线','食品压片车间')),
              (('色谱','实验室','检验','检测','留样'),('食品工厂实验室','食品工厂质检')),
              (('仓库','仓储','保税仓','选仓'),('食品仓储','食品工厂仓库')))
    for triggers, words in groups:
        if any(trigger in text for trigger in triggers):return list(words)
    # A short original direction remains useful; avoid sending an entire speech
    # or camera instructions to a keyword search engine.
    broad = re.sub(r'特写|近景|镜头|画面|内部|具体|逐帧|细节|缓慢|清晰|展示', '', text).strip(' ，。；、')
    return [broad] if broad and len(broad)<=24 else ['保健食品生产']


def _verification_generation(platform):
    """Read the existing platform verification generation without modifying it."""
    from material_search import STATE_DIR
    path=STATE_DIR/'material-search.sqlite3'
    try:
        with sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=5) as conn:
            row=conn.execute('SELECT COALESCE(MAX(id),0),COALESCE(MAX(resolved_at),0),SUM(CASE WHEN resolved_at IS NULL THEN 1 ELSE 0 END) FROM verification WHERE platform=?',(platform,)).fetchone()
        return [row[0],row[1],row[2] or 0]
    except (sqlite3.Error,OSError):return None

def _previous_empty(identity,keyword,platform,generation):
    if not identity or generation is None:return None
    root=DATA/'自动补素材'
    for path in root.glob('*/补充报告.json'):
        try:
            if time.time()-path.stat().st_mtime>900:continue
            data=json.loads(path.read_text('utf-8-sig'))
            if data.get('request_identity')!=identity:continue
            for row in data.get('searches',[]):
                if (row.get('keyword')==keyword and row.get('platform')==platform and
                    row.get('verification_generation')==generation and row.get('items')==[] and
                    not row.get('error') and not row.get('reused_zero') and
                    0<=time.time()-float(row.get('searched_at') or 0)<=900):
                    return str(path)
        except (OSError,ValueError,TypeError):continue
    return None


class ArchiveError(RuntimeError):
    pass


def _join_adjacent_short_shots(shots, parent, folder, source_id):
    """Join adjacent short cuts only after decoding the boundary as one scene."""
    result = []
    index = 0
    while index < len(shots):
        shot = shots[index]
        start, end = float(shot['start']), float(shot['end'])
        if end - start >= MIN_SHOT_SECONDS or index + 1 >= len(shots):
            result.append(shot)
            index += 1
            continue
        following = shots[index + 1]
        next_start, next_end = float(following['start']), float(following['end'])
        if (abs(next_start - end) > .08 or next_end - start < MIN_SHOT_SECONDS
                or next_end - start > 10 or excluded_factory_shot(source_id, start, next_end)):
            result.append(shot)
            index += 1
            continue
        destination = Path(folder) / ('joined-' + str(index) + '.mp4')
        if not destination.exists():
            process = subprocess.run([str(runtime_path('ffmpeg')), '-nostdin', '-v', 'error', '-y',
                '-ss', str(start), '-i', str(parent), '-t', str(next_end-start), '-an',
                '-c:v', 'libx264', '-crf', '18', '-pix_fmt', 'yuv420p', str(destination)],
                capture_output=True, timeout=180)
            if process.returncode:
                result.append(shot)
                index += 1
                continue
        scene = subprocess.run([str(runtime_path('ffmpeg')), '-nostdin', '-i', str(destination),
            '-vf', "select='gt(scene,0.12)',showinfo", '-an', '-f', 'null', '-'],
            capture_output=True, text=True, encoding='utf8', errors='replace', timeout=180)
        if scene.returncode or 'pts_time:' in scene.stderr:
            result.append(shot)
            index += 1
            continue
        result.append({'file':destination.name, 'start':start, 'end':next_end,
                       'joined_sources':[shot['file'], following['file']]})
        index += 2
    return result


def _split_long_shots(shots, folder):
    """Bound cleanup work while retaining each uninterrupted source interval."""
    result = []
    for shot in shots:
        start, end = float(shot['start']), float(shot['end'])
        duration = end - start
        if duration <= 12:
            result.append(shot)
            continue
        count = math.ceil(duration / 11.5)
        source = Path(folder) / shot['file']
        source_key = sha(source)[:16]
        sections = []
        for section in range(count):
            begin = duration * section / count
            length = duration / count
            destination = Path(folder) / f'bounded-{source_key}-{section}.mp4'
            if not destination.exists():
                process = subprocess.run([str(runtime_path('ffmpeg')),'-nostdin','-v','error','-y',
                    '-ss',str(begin),'-i',str(source),'-t',str(length),'-an',
                    '-c:v','libx264','-crf','18','-pix_fmt','yuv420p',str(destination)],
                    capture_output=True,timeout=180)
                if process.returncode:
                    sections=[]
                    break
            sections.append({'file':destination.name,'start':start+begin,
                             'end':start+begin+length,'bounded_source':shot['file']})
        result.extend(sections or [shot])
    return result


def _archive_original(db, parent, digest, split):
    """Verify the complete original and commit archive provenance before removing it.

    Existing benchmark reference data is updated only when it still identifies
    the same original. Copy, verify, metadata and DB updates precede deletions.
    """
    from store import atomic
    parent = Path(parent)
    if not re.fullmatch(r'[a-f0-9]{64}', digest) or not parent.is_file() or sha(parent) != digest:
        raise ValueError('归档前原片指纹不符')
    row = db.execute('SELECT data FROM refs WHERE id=?', (digest,)).fetchone()
    if not row: raise ValueError('归档前缺少来源数据库记录')
    record = json.loads(row[0]); duration = float(record.get('duration') or 0)
    if duration <= 0: raise ValueError('归档前缺少原片时长')
    documents = []
    for meta in Path(split).rglob('来源.json'):
        doc = json.loads(meta.read_text('utf-8-sig'))
        if doc.get('对标库ID') != digest: continue
        for shot in doc.get('镜头', []):
            start, end = float(shot['start']), float(shot['end'])
            if not (0 <= start < end <= duration + .05): raise ValueError('拆镜区间超出父原片')
        documents.append((meta, doc))
    if not documents: raise ValueError('归档前缺少拆镜来源记录')
    ARCHIVE.mkdir(parents=True, exist_ok=True)
    target = ARCHIVE / (digest + '.mp4')
    if target.exists():
        if not target.is_file() or sha(target) != digest: raise ValueError('归档位置存在指纹冲突')
    else:
        temporary = ARCHIVE / (digest + '.' + uuid.uuid4().hex + '.pending')
        try:
            shutil.copyfile(parent, temporary)
            if sha(temporary) != digest: raise ValueError('归档副本校验失败')
            os.replace(temporary, target)
        finally:
            if temporary.exists(): temporary.unlink()
    evidence = {'sha256':digest, 'duration':duration, 'archive_path':str(target), 'verified_at':time.time()}
    for meta, doc in documents:
        doc['原片'] = str(target); doc['archive_evidence'] = evidence
        atomic(meta, json.dumps(doc, ensure_ascii=False, indent=2))
    clean_meta = NETWORK / '自动补充' / digest / '来源.json'
    if clean_meta.is_file():
        doc = json.loads(clean_meta.read_text('utf-8-sig'))
        if doc.get('对标库ID') != digest: raise ValueError('已登记来源与归档原片不一致')
        doc['原片'] = str(target); doc['archive_evidence'] = evidence
        atomic(clean_meta, json.dumps(doc, ensure_ascii=False, indent=2))
    old_ref = Path(record.get('path') or '')
    if old_ref.is_file():
        if sha(old_ref) != digest: raise ValueError('对标库原片指纹不符')
        record['path'] = str(target)
        with db:
            db.execute('UPDATE refs SET data=? WHERE id=?', (json.dumps(record, ensure_ascii=False), digest))
    elif old_ref != target:
        raise ValueError('对标库原片缺失，保留下载副本待核查')
    # Only remove the two canonical source copies; never delete arbitrary paths.
    canonical_ref = (DATA / 'references' / digest / 'reference.mp4').resolve()
    if old_ref.is_file() and old_ref.resolve() == canonical_ref and old_ref.resolve() != target.resolve(): old_ref.unlink()
    if parent.resolve() != target.resolve(): parent.unlink()
    return target

def register_external_shot(verified, cleanup, before, *, folder, parent, parent_sha, source,
                           source_start, source_end, platform, url, source_page, query):
    """Register only a shot verified by the shared intake, with original time provenance."""
    import hashlib
    from contextlib import closing
    from source_caption_guard import verify_auto_cleanup
    from store import atomic
    from visual_index import connect as visual_connect, is_library_footage

    file = Path(verified['file'])
    digest = verified['sha']
    if not is_library_footage(file, 'external') or sha(file) != digest:
        raise ValueError('清理镜头未进入正式素材库或文件指纹不符')
    verify_auto_cleanup(file, cleanup)
    visual = verified['visual_evidence']
    frames = []
    for index, second in enumerate(visual['frames']):
        frame = folder / f'{digest}-frame-{index}.png'
        subprocess.run([str(runtime_path('ffmpeg')), '-nostdin', '-v', 'error', '-y', '-ss', str(second),
                        '-i', str(file), '-frames:v', '1', str(frame)], capture_output=True, check=True, timeout=60)
        frames.append({'file':str(frame), 'sha256':sha(frame), 'seconds':second})
    visual['frame_files'] = frames
    start = source_start + float(cleanup.get('start_seconds', 0))
    end = min(source_end, source_start + float(cleanup['end_seconds']))
    description = '食品生产 ' + query + '；' + '；'.join(visual['answers'])
    row = {'file':str(file), 'sha256':digest, 'start':0., 'end':verified['end'],
           'original_sha256':parent_sha, 'original_offset':start, 'description':description,
           'category':'同类食品工厂参考', 'group':str(source.get('作品ID') or ''),
           'dosage_tags':verified['dosage_tags'], 'stage_tags':verified['stage_tags'],
           'process_tags':verified['process_tags'], 'factory_context':verified.get('factory_context'),
           'label':'同类食品工厂实拍参考',
           'automatic_verification':{'visual':visual, 'before_cleanup':before, 'cleanup':cleanup},
           'source':{'platform':platform, 'url':url, 'source_page':source_page, 'parent_sha256':parent_sha,
                     'start':start, 'end':end, 'raw_shot_sha256':cleanup['source_sha256']}}
    index = DATA/'食品生产素材内容核查.json'
    metadata = folder/'来源.json'
    with _registration_lock():
        inventory = json.loads(index.read_text('utf-8-sig')) if index.exists() else {'version':1, 'items':[]}
        origin = json.loads(metadata.read_text('utf-8-sig')) if metadata.exists() else {
            '来源':platform, '作品ID':source.get('作品ID'), '标题':source.get('标题'), '链接':url,
            '来源页':source_page, '对标库ID':parent_sha, '原片':str(parent), '镜头':[]}
        if not any(entry.get('file') == file.name for entry in origin['镜头']):
            origin['镜头'].append({'file':file.name, 'start':start, 'end':end, 'visual':description, 'cleanup':cleanup})
            atomic(metadata, json.dumps(origin, ensure_ascii=False, indent=2))
        existing = next((i for i, entry in enumerate(inventory['items']) if entry.get('sha256') == digest), None)
        changed = existing is None
        if changed:
            inventory['items'].append(row)
        else:
            prior_cleanup = (inventory['items'][existing].get('automatic_verification') or {}).get('cleanup') or {}
            if prior_cleanup and prior_cleanup.get('policy') != cleanup['policy']:
                inventory['items'][existing] = row
                changed = True
        if changed:
            atomic(index, json.dumps(inventory, ensure_ascii=False, indent=2))
        catalogued = changed or inventory['items'][existing].get('file') == str(file)
    if catalogued:
        observed = []
        for second, answer in zip(visual['frames'], visual['answers']):
            pixels = subprocess.check_output([str(runtime_path('ffmpeg')), '-nostdin', '-v', 'error', '-ss', str(second),
                '-i', str(file), '-frames:v', '1', '-vf', 'scale=384:384:force_original_aspect_ratio=decrease',
                '-f', 'image2pipe', '-c:v', 'mjpeg', '-'], stderr=subprocess.PIPE, timeout=60)
            if not pixels:
                raise ValueError('成片选镜所需三帧证据保存失败')
            observed.append({'seconds':second, 'text':answer, 'question':visual['question'],
                             'frame_sha256':hashlib.sha256(pixels).hexdigest()})
        with closing(visual_connect()) as db, db:
            db.execute("""INSERT OR REPLACE INTO observations
                (sha,start,end,path,source_kind,previous_description,frames_json,status,updated_at)
                VALUES(?,?,?,?,?,?,?,?,?)""",
                (digest, 0., verified['end'], str(file), 'external', description,
                 json.dumps(observed, ensure_ascii=False), 'observed', str(time.time())))
            db.execute('INSERT OR IGNORE INTO aliases VALUES(?,?)', (digest, str(file)))
    return {**verified, 'text':description, 'newly_registered':existing is None}


def auto_find(db, query, length, *, search_fn=None, cleanup_fn=None, model_factory=None, exclude_source_ids=None, on_progress=None, allow_candidate=None, visual_query=None, request_identity=None, collect_all=False, archive_original=False, downloaded_sources=None, defer_gpu=False):
    """Find and register a cleaned, visually verified external shot for one need."""
    from material_search import search_material
    from fixed_douyin import MaterialChallenge
    from gpu_slot import GpuBusy
    from network_shots import ShotReviewError, verify_visual, vet_production_shot
    from shot_cleanup import probe
    from store import atomic
    from render import voice_cache_lock
    use_saved_zero = search_fn is None and bool(request_identity)
    search_fn = search_fn or search_material
    if cleanup_fn is None:
        from shot_cleanup import clean_shot
        cleanup_fn = clean_shot
    if defer_gpu:
        # CPU-first intake: screening runs on the CPU while another job holds the GPU; a shot that
        # passes and needs GPU text cleanup stops this source so the caller queues it for the GPU.
        from gpu_slot import GpuBusy, held_by_other
        gpu_cleanup = cleanup_fn
        def cleanup_fn(*args, **kwargs):
            if held_by_other(): raise GpuBusy('有镜头通过初筛，等显卡去字')
            return gpu_cleanup(*args, **kwargs)
    run_dir = DATA / '自动补素材' / uuid.uuid4().hex
    run_dir.mkdir(parents=True, exist_ok=True)
    visual_query = str(visual_query or query)
    report = {'query': query, 'visual_query':visual_query, 'request_identity':request_identity, 'length': length, 'searches': [], 'downloads': [], 'rejected': [], 'accepted': [], 'report_path': str(run_dir / '补充报告.json')}
    def save():
        atomic(run_dir / '补充报告.json', json.dumps(report, ensure_ascii=False, indent=2))
    seen_urls = set()
    excluded_ids = {str(x) for x in (exclude_source_ids or [])}
    searches = [(keyword, ('抖音', '小红书')) for keyword in _keywords(query)]
    for keyword, platforms in searches:
        for platform in platforms:
            if on_progress: on_progress('搜索 '+platform+'：'+keyword)
            generation=_verification_generation(platform) if use_saved_zero else None
            previous=_previous_empty(request_identity,keyword,platform,generation) if use_saved_zero else None
            if previous:
                response={'items':[],'error':None}
            else:
                try:
                    response = search_fn(keyword, platform)
                except Exception as exc:
                    response = {'items': [], 'error': str(exc)}
            found = response.get('items') or []
            if on_progress: on_progress(platform+' 搜索 '+keyword+'：找到 '+str(len(found))+' 条'+('（复用本工单零结果）' if previous else ''))
            # Only store a generation when it is stable across the actual
            # request; an error/challenge is never an authoritative zero.
            after=_verification_generation(platform) if use_saved_zero else None
            report['searches'].append({'keyword': keyword, 'platform': platform, 'items': found, 'error': response.get('error'),
                'verification_generation':generation if generation==after else None,'searched_at':time.time(),
                'reused_zero':bool(previous),'previous_report':previous})
            save()
            for candidate in found:
                url = str(candidate.get('url') or '')
                title = str(candidate.get('desc') or '')
                from factory_product_scope import source_is_only_excluded
                if not url or url in seen_urls:
                    continue
                if (str(candidate.get('id') or '') in excluded_ids or source_is_only_excluded(title)
                        or excluded_factory_media('', source_title=title)):
                    report['rejected'].append({'url':url,'reason':'作品有既有排除证据或只指向不支持的产品'})
                    save()
                    continue
                seen_urls.add(url)
                try:
                    if downloaded_sources is None:
                        results = fetch(db, url, settings(db), None)
                    else:
                        key = str(downloaded_sources.get(url) or '')
                        if not re.fullmatch(r'[a-f0-9]{64}', key): raise ValueError('未提供已下载原片指纹')
                        results = [{'url':url, 'status':'跳过', 'reason':'复核已下载原片', 'id':key}]
                    report['downloads'].extend(results); save()
                    if on_progress: on_progress('下载候选：'+url+'；已处理 '+str(len(report['downloads']))+' 条')
                    for result in results:
                        parent_sha = str(result.get('id') or '')
                        if result.get('status') not in ('成功', '跳过') or parent_sha in excluded_ids or not re.fullmatch(r'[a-f0-9]{64}', parent_sha):
                            continue
                        parent = DATA / 'benchmark_inbox' / (parent_sha + '.mp4')
                        archived = ARCHIVE / (parent_sha + '.mp4')
                        if not parent.is_file() and archive_original and archived.is_file() and sha(archived)==parent_sha:
                            parent.parent.mkdir(parents=True, exist_ok=True)
                            shutil.copy2(archived, parent)
                        if not parent.is_file() or sha(parent) != parent_sha:
                            raise ValueError('下载原片指纹不符')
                        # Each parent has one process running split/clean/register at a time.
                        with voice_cache_lock(DATA, parent_sha), ExitStack() as source_resources:
                            shared_model = (model_factory or Model)() if collect_all else None
                            visual_options = {}
                            if shared_model is not None:
                                source_resources.callback(shared_model.close)
                                visual_options={'shared_model':shared_model}
                            index = DATA / '食品生产素材内容核查.json'
                            known = json.loads(index.read_text('utf-8-sig')).get('items', []) if index.exists() else []
                            existing = []
                            from factory_product_scope import eligible, source_context, source_allows_cross_shot_context
                            share_context = source_allows_cross_shot_context(title)
                            factory_context = (candidate.get('factory_context') or source_context(title, url)) if share_context else None
                            for row in known:
                                if row.get('original_sha256') != parent_sha or not eligible(row): continue
                                file = Path(row.get('file') or '')
                                if file.is_file() and sha(file) == row.get('sha256'):
                                    if (share_context and not factory_context and row.get('dosage_tags')
                                            and (row.get('source') or {}).get('url') == url):
                                        factory_context={'verified':True,'source_url':url,'forms':row['dosage_tags'],
                                                         'evidence':{'shot_sha256':row['sha256'],'source_sha256':parent_sha}}
                                    existing.append({'id':row['sha256']+'@0', 'file':str(file), 'sha':row['sha256'],
                                        'start':0., 'end':float(row['end']), 'text':row.get('description',''), 'origin':'external',
                                        'factory_context':(row.get('factory_context') or factory_context) if share_context else None})
                            if allow_candidate:
                                existing=[x for x in existing if allow_candidate(x,x['start'],length)]
                            matches = verify_visual(visual_query, existing, length, model_factory=model_factory, **visual_options)
                            if matches and not collect_all:
                                report['accepted'].append(matches[0]); save(); return report
                            parent_info = probe(parent)
                            parent_size = [parent_info['width'], parent_info['height']]
                            split = run_dir / parent_sha
                            runtime=WORKSPACE/'WHFactory/runtime/python/python.exe'
                            cmd=[str(runtime if runtime.is_file() else Path(sys.executable)),str(PROTOTYPES/'split_shots.py'),str(split),'食品工厂',parent_sha]
                            proc=subprocess.run(cmd,capture_output=True,text=True,encoding='utf8',errors='replace',timeout=1800)
                            if proc.returncode: raise ValueError('拆镜失败：'+proc.stderr[-800:])
                            for metadata in split.rglob('来源.json'):
                                source=json.loads(metadata.read_text('utf-8-sig'))
                                if source.get('对标库ID') != parent_sha: continue
                                shots = _join_adjacent_short_shots(source.get('镜头', []), parent,
                                                                  metadata.parent, source.get('作品ID'))
                                shots = _split_long_shots(shots, metadata.parent)
                                joined = [shot for shot in shots if shot.get('joined_sources') or shot.get('bounded_source')]
                                if joined:
                                    existing_names = {shot.get('file') for shot in source.get('镜头', [])}
                                    source['镜头'].extend(shot for shot in joined if shot['file'] not in existing_names)
                                    atomic(metadata,json.dumps(source,ensure_ascii=False,indent=2))
                                for shot in shots:
                                    start,end=float(shot['start']),float(shot['end'])
                                    raw=metadata.parent / shot['file']
                                    if not raw.is_file() or end-start < MIN_SHOT_SECONDS or excluded_factory_shot(source.get('作品ID'),start,end) or excluded_factory_media(raw,sha(raw)):
                                        continue
                                    raw_sha=sha(raw)
                                    raw_item={'id':raw_sha+'@0','file':str(raw),'sha':raw_sha,'start':0.,'end':end-start,'text':str(candidate.get('desc') or query),'origin':'external', 'factory_context':factory_context,'original_size':parent_size}
                                    folder=NETWORK/'自动补充'/parent_sha
                                    try:
                                        verified, proof, before = vet_production_shot(
                                            raw_item, folder, query=visual_query, model_factory=model_factory,
                                            cleanup_fn=cleanup_fn, **visual_options)
                                        item = register_external_shot(
                                            verified, proof, before, folder=folder, parent=parent, parent_sha=parent_sha,
                                            source=source, source_start=start, source_end=end, platform=platform,
                                            url=url, source_page=candidate.get('source_page') or url, query=query)
                                    except (TimeoutError, subprocess.TimeoutExpired):
                                        raise
                                    except ShotReviewError as exc:
                                        report['rejected'].append({'file':str(raw),'reason':exc.reason,'detail':exc.detail})
                                        continue
                                    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
                                        report['rejected'].append({'file':str(raw),'reason':'技术错误','detail':str(exc)})
                                        continue
                                    if share_context and not factory_context and len(item['dosage_tags']) == 1:
                                        factory_context={'verified':True,'source_url':url,'forms':item['dosage_tags'],
                                                         'evidence':{'shot_sha256':item['sha'],'source_sha256':parent_sha}}
                                    if allow_candidate and not allow_candidate(item,item['start'],length):
                                        report.setdefault('registered_not_used',[]).append(item);save();continue
                                    report['accepted'].append(item);save()
                                    if on_progress: on_progress('使用镜头：'+item['file'])
                                    if not collect_all: return report
                            if archive_original:
                                try: archived_path = _archive_original(db, parent, parent_sha, split)
                                except Exception as exc: raise ArchiveError(str(exc)) from exc
                                evidence = None
                                for metadata_path in split.rglob('来源.json'):
                                    archived_metadata = json.loads(metadata_path.read_text('utf-8-sig'))
                                    if archived_metadata.get('对标库ID') == parent_sha:
                                        evidence = archived_metadata.get('archive_evidence')
                                        break
                                output_metadata = NETWORK/'自动补充'/parent_sha/'来源.json'
                                if output_metadata.is_file() and evidence:
                                    with _registration_lock():
                                        recorded = json.loads(output_metadata.read_text('utf-8-sig'))
                                        recorded['archive_evidence'] = evidence
                                        atomic(output_metadata,json.dumps(recorded,ensure_ascii=False,indent=2))
                                report.setdefault('archived', []).append(str(archived_path)); save()
                except (TimeoutError, subprocess.TimeoutExpired, ArchiveError, MaterialChallenge, GpuBusy):
                    save()
                    raise
                except Exception as exc:
                    report['rejected'].append({'url':url,'reason':str(exc)});save()
    save()
    return report


def replenish(keywords, limit=None, search_fn=None, model_factory=Model, selected_items=None, exclude_source_ids=None, existing_quarantine=None, shot_names=None):
    """Compatibility entry for manual requests; same automatic screening path."""
    if existing_quarantine or shot_names:
        raise ValueError('指定旧待核素材请使用已审核镜头登记')
    if not keywords and not selected_items: raise ValueError('请输入搜索词或指定作品')
    if selected_items:
        candidates=[]
        for item in selected_items:
            key=str(item.get('id') or '')
            url=str(item.get('url') or ('https://www.douyin.com/video/'+key if key.isdigit() else ''))
            if not url: raise ValueError('指定作品缺少可用的公开作品地址')
            candidates.append({'id':key,'url':url,'desc':str(item.get('title') or item.get('desc') or '')})
        query=' '.join(str(x.get('desc') or '') for x in candidates) or '食品生产工厂'
        keywords=[query]
        search_fn=lambda keyword,platform: {'items': [x for x in candidates if ('小红书' if ('xiaohongshu.com' in x['url'] or 'xhslink.com' in x['url']) else '抖音') == platform], 'error':None}

    db=connect()
    try:
        reports=[auto_find(db,str(keyword),.8,search_fn=search_fn,model_factory=model_factory,exclude_source_ids=exclude_source_ids) for keyword in keywords]
        return {'searches':[s for r in reports for s in r['searches']], 'downloads':[d for r in reports for d in r['downloads']],
                'accepted':[a for r in reports for a in r['accepted']], 'errors':[e for r in reports for e in r['rejected']],
                'newly_registered':sum(len(r['accepted']) for r in reports)}
    finally: db.close()

def register_reviewed(review_file):
    """Register independently reviewed shot records; verify both parent and clip identities."""
    from store import atomic
    review_path=Path(review_file); review=json.loads(review_path.read_text('utf-8-sig'))
    records=review.get('only_reviewed_scenes')
    if not isinstance(records,list) or not records: raise ValueError('缺少逐镜核查清单')
    target=DATA/'食品生产素材内容核查.json'
    grouped={}; result=[]
    for row in records:
        clip=Path(row['file']); parent=DATA/'benchmark_inbox'/(row['source_sha256']+'.mp4')
        if not parent.is_file(): parent=ARCHIVE/(row['source_sha256']+'.mp4')
        if not clip.is_file() or sha(clip)!=row['clip_sha256']:raise ValueError('核查镜头缺失或SHA不符：'+str(clip))
        if not parent.is_file() or sha(parent)!=row['source_sha256']:raise ValueError('核查父原片缺失或SHA不符：'+str(parent))
        if excluded_factory_media(clip,row['clip_sha256']) or row['work_id'] in EXCLUDED_REFERENCE_IDS or excluded_factory_shot(row['work_id'],row['start'],row['end']):raise ValueError('镜头在当前排除范围：'+str(clip))
        meta_path=clip.parent/'来源.json'; meta=json.loads(meta_path.read_text('utf-8-sig'))
        if str(meta.get('作品ID'))!=str(row['work_id']) or str(meta.get('对标库ID'))!=row['source_sha256']:
            raise ValueError('镜头来源身份不符：'+str(clip))
        original=next((x for x in meta.get('镜头',[]) if x.get('file')==clip.name),None)
        if not original or abs(float(original['start'])-float(row['start']))>.011 or abs(float(original['end'])-float(row['end']))>.011:
            raise ValueError('镜头父原片时间不符：'+str(clip))
        grouped.setdefault((str(meta_path),row['work_id']),[]).append((row,meta))
    with _registration_lock():
        inventory=json.loads(target.read_text('utf-8-sig')) if target.exists() else {'version':1,'items':[]}
        for (_,work),entries in grouped.items():
            source=entries[0][1]; folder=NETWORK/'跨境保健食品工厂'/Path(entries[0][0]['file']).parent.name
            folder.mkdir(parents=True,exist_ok=True); mp=folder/'来源.json'
            out=json.loads(mp.read_text('utf-8-sig')) if mp.exists() else {**source,'镜头':[]}
            if str(out.get('对标库ID'))!=str(source.get('对标库ID')):raise ValueError('已有目录父源不符')
            for row,_ in entries:
                src=Path(row['file']);dst=folder/src.name
                if dst.exists() and sha(dst)!=row['clip_sha256']:raise ValueError('已有镜头SHA冲突')
                if not dst.exists():shutil.copy2(src,dst)
                item={'file':str(dst),'sha256':row['clip_sha256'],'start':0,'end':float(row['end'])-float(row['start']),
                      'original_sha256':row['source_sha256'],'original_offset':float(row['start']),
                      'description':row['visual'],'category':'同类食品工厂参考','reviewed':True,
                      'review_basis':'来源与画面独立逐镜核查；非人员A审批','group':str(work),'label':row.get('display_label','同类食品工厂实拍参考')}
                if not any(x.get('sha256')==item['sha256'] for x in inventory['items']): inventory['items'].append(item)
                if not any(x.get('file')==dst.name for x in out['镜头']):out['镜头'].append({'file':dst.name,'start':row['start'],'end':row['end'],'visual':row['visual']})
                result.append(item)
            atomic(mp,json.dumps(out,ensure_ascii=False,indent=2))
        atomic(target,json.dumps(inventory,ensure_ascii=False,indent=2))
    return {'registered':len(result),'items':result,'index':str(target)}



def parse_keyword_document(path=None):
    """Read the maintained keyword document afresh for each new batch."""
    path = Path(path or Path.home() / 'Desktop' / '素材搜索关键词.txt')
    words = re.split(r"[\s,，、;；]+", path.read_text(encoding='utf-8-sig'))
    return list(dict.fromkeys(x.strip() for x in words if x.strip()))


def _replenish_batch(*, keywords=(), links=(), job_id=None, keyword_document=False, on_progress=None):
    """Persist each completed search and candidate so a paused batch can resume.

    A job ID identifies one immutable request. Keyword documents are read only
    when a job is created; a resumed job continues its original snapshot.
    """
    from store import atomic
    from material_search import search_material, verification_status, related_keywords, keyword_variants, search_word_allowed
    from downloads import urls as extract_urls, platform as url_platform
    from fixed_douyin import MaterialChallenge
    if job_id is None: job_id = uuid.uuid4().hex
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,120}', str(job_id)):
        raise ValueError('任务编号无效')
    folder = DATA / '补素材批次'
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (str(job_id) + '.json')
    def normalized(values):
        if isinstance(values, str): values = [values]
        return list(dict.fromkeys(str(x).strip() for x in values if str(x).strip()))
    words = normalized(keywords)
    raw_links = normalized(links)
    found_links = list(dict.fromkeys(u for value in raw_links for u in extract_urls(value)))
    if raw_links and not found_links: raise ValueError('没有找到有效的抖音链接')
    if any(url_platform(u) != '抖音' for u in found_links): raise ValueError('只支持抖音链接')
    # Every search result is downloaded; there is no per-keyword cap (sources already on disk are skipped by hash).
    request = {'keywords':words, 'links':found_links, 'keyword_document':bool(keyword_document)}
    if path.exists():
        state = json.loads(path.read_text('utf-8-sig'))
        previous = {k: v for k, v in state.get('request', {}).items() if k != 'limit'}  # jobs saved before the cap was removed
        if previous != request and (words or found_links or keyword_document):
            raise ValueError('任务编号已用于不同的补素材请求')
    else:
        all_words = list(dict.fromkeys(words + (parse_keyword_document() if keyword_document else [])))
        if not all_words and not found_links: raise ValueError('请输入关键词或抖音链接')
        state = {'version':1, 'job_id':str(job_id), 'request':request, 'phase':'searching',
                 'verification_required':False, 'runs':[{'keyword':w,'searched':False,'candidates':[],'results':[]} for w in all_words]}
        if found_links:
            state['runs'].append({'keyword':'指定链接','searched':True,'candidates':[{'url':u,'id':'','desc':''} for u in found_links], 'results':[]})
    guard = threading.RLock()  # state and checkpoint: searching, downloading and worker threads share them
    def save():
        with guard:
            for attempt in range(5):
                try: text = json.dumps(state, ensure_ascii=False, indent=2); break
                except RuntimeError:  # the search thread changed the state mid-dump; take it again
                    if attempt == 4: raise
                    time.sleep(.05)
            atomic(path, text)
    def result(): return {**state, 'checkpoint':str(path)}
    save()
    if state['phase'] == 'completed': return result()
    # A pending Douyin verification pauses searching only; works already found keep downloading and processing.
    def search_paused(): return any(x.get('platform') == '抖音' for x in verification_status())
    state['verification_required'] = False
    db = connect()
    try:
        state['phase']='searching'
        save()
        from factory_product_scope import source_is_only_excluded
        for run in state['runs']:
            # A browser-profile failure (e.g. the profile was busy in another process) is not a verdict on
            # the work: drop it so the next run downloads that work again.
            if any(transient_download_failure(item) for item in run.get('prefetched',[])):
                run['prefetched']=[item for item in run['prefetched'] if not transient_download_failure(item)]
            run['results']=[item for item in run['results'] if not transient_download_failure(item)]
        save()
        prefetched={item['url']:item for run in state['runs'] for item in run.get('prefetched',[])}
        finished={item['url'] for run in state['runs'] for item in run['results']}
        from gpu_slot import GpuBusy, yield_to_gpu_jobs
        from concurrent.futures import ThreadPoolExecutor
        workers = max(1, int(os.environ.get('MIXCUT_REPLENISH_WORKERS') or 4))
        # One vision server for the whole batch (2026-12-09): it stays loaded between works and serves
        # the worker threads in parallel slots; per-work model starts and idle GPU time are gone.
        shared = SharedVision(lambda: Model(cpu_when_busy=True, parallel=workers))
        def locked_save():
            with guard: save()
        def process(run, candidate, defer_gpu):
            url = str(candidate.get('url') or '')
            receipt=prefetched.get(url,{})
            # Reuse the existing screening/cleanup/registration path on a
            # single saved candidate; no second platform search is made.
            def candidate_search(keyword, platform):
                return {'items':[candidate] if platform == '抖音' else [], 'error':None}
            work_db = connect()  # sqlite connections stay on the thread that opened them
            try:
                report = auto_find(work_db, run['keyword'], .8, search_fn=candidate_search,
                                   model_factory=lambda: shared, on_progress=on_progress,
                                   collect_all=True, archive_original=True, downloaded_sources={url:receipt['reference']},
                                   defer_gpu=defer_gpu)
                purged = None if halt.is_set() else purge_unusable_source(work_db, receipt['reference'], url, report)
            finally:
                work_db.close()
            with guard:
                run['results'].append({'url':url, 'downloads':receipt['downloads'], 'accepted':report['accepted'],
                                       'rejected':report['rejected'], 'archived':report.get('archived', []), 'report_path':report['report_path'],
                                       **({'purged':purged} if purged else {})})
                count_funnel(report)
                save()
        # Stage tally for this run (2026-12-09): shots seen, passed the visual judge, registered, and
        # where the rest were lost. Shots passing the judge with none registered pause the batch.
        funnel = {'works':0, 'shots':0, 'passed_visual':0, 'registered':0, 'lost_after_visual':{}}
        state['funnel'] = funnel
        halt = threading.Event()
        last_report = [time.monotonic()]
        def count_funnel(report):
            accepted = report.get('accepted') or []
            rejected = [x for x in report.get('rejected') or [] if 'file' in x]
            funnel['works'] += 1
            funnel['shots'] += len(accepted) + len(rejected)
            funnel['registered'] += len(accepted)
            lost = [x for x in rejected if x.get('reason') not in JUDGE_REASONS]
            funnel['passed_visual'] += len(accepted) + len(lost)
            for x in lost:
                key = str(x.get('reason') or '未说明') + ('：' + str(x.get('detail'))[:60] if x.get('detail') else '')
                funnel['lost_after_visual'][key] = funnel['lost_after_visual'].get(key, 0) + 1
            if on_progress and time.monotonic() - last_report[0] >= 600:
                last_report[0] = time.monotonic()
                on_progress('漏斗：作品 %(works)d，镜头 %(shots)d，过画面判断 %(passed_visual)d，入库 %(registered)d' % funnel)
            if funnel['passed_visual'] >= FUNNEL_ALARM and not funnel['registered'] and not halt.is_set():
                halt.set()
                worst = sorted(funnel['lost_after_visual'].items(), key=lambda kv: -kv[1])[:3]
                state['funnel_alarm'] = ('%d 个镜头过了画面判断，入库 0，批次已暂停。卡在：' % funnel['passed_visual']
                                         + '；'.join('%s（%d）' % kv for kv in worst))
                if on_progress: on_progress('漏斗报警：' + state['funnel_alarm'])
        # Pass 1 runs while other jobs hold the GPU: CPU screening finishes every source it can;
        # a source with a shot that needs GPU text cleanup waits for pass 2 (not saved, so a restart retries it).
        # Downloads (one at a time, fixed account) run on this thread while the pool processes
        # what has already arrived (2026-12-09).
        waiting = []
        scheduled = set()
        duplicates = []
        def screen(item):
            run, candidate = item
            url = str(candidate.get('url') or '')
            if halt.is_set(): return  # paused by the funnel alarm; not recorded, so a rerun does it
            if on_progress: on_progress('处理素材：' + url)
            try:
                process(run, candidate, True)
            except GpuBusy:
                with guard:
                    waiting.append((run, candidate))
                    state['gpu_waiting'] = len(waiting); save()
                if on_progress: on_progress('等显卡去字：' + url)
        def ready(run, candidate):
            """Record a work that needs no processing, or tell the caller to schedule it."""
            url = str(candidate.get('url') or '')
            with guard:
                if not url or any(x.get('url') == url for x in run['results']): return False
                if url in scheduled:
                    duplicates.append((run, url)); return False
                previous=next((x for prior in state['runs'] if prior is not run for x in prior['results'] if x.get('url')==url),None)
                if previous:
                    run['results'].append({'url':url,'downloads':[],'accepted':[],'rejected':[],
                                           'reused_report':previous.get('report_path'),
                                           'reason':'同一批次已处理此作品'})
                    save()
                    return False
                receipt=prefetched.get(url,{})
                if not receipt.get('reference'):
                    run['results'].append({'url':url,'downloads':receipt.get('downloads',[]),
                                           'accepted':[],'rejected':[],
                                           'reason':receipt.get('reason') or '没有原片供核对'})
                    save()
                    return False
                if purged_source(db, receipt['reference']):
                    run['results'].append({'url':url,'downloads':receipt.get('downloads',[]),'accepted':[],'rejected':[],
                                           'reason':'整篇已核过没有可用镜头，原片已删除'})
                    save()
                    return False
                scheduled.add(url)
                return True
        # Works already downloaded start processing now; searching and downloading continue on this
        # thread and feed the pool as new works arrive (2026-12-09).
        futures = []
        pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix='replenish')
        def submit(run, candidate):
            if ready(run, candidate): futures.append(pool.submit(screen, (run, candidate)))
        try:
            for run in list(state['runs']):
                for candidate in run['candidates']:
                    if str(candidate.get('url') or '') in prefetched: submit(run, candidate)
            search_module=importlib.util.spec_from_file_location('mixcut_search_batch',PROTOTYPES/'search_batch.py')
            search_batch=importlib.util.module_from_spec(search_module)
            search_module.loader.exec_module(search_batch)
            if not str(job_id).startswith('render-'):
                # Per typed keyword (user rules, 2026-12-09): one level of Douyin 「大家都在搜」 words, then every
                # typed and related word split into 跨境/进口 + product + factory parts and recombined. Render rounds
                # stay on their own keywords; added words are never expanded again.
                def add(seed, words):
                    known = {run['keyword'] for run in state['runs']}
                    state['runs'].extend({'keyword':w,'searched':False,'candidates':[],'results':[],'related_from':seed['keyword']}
                                         for w in dict.fromkeys(words) if w not in known)
                # Added words still waiting for their search are re-checked against the current word gate.
                state['runs'] = [run for run in state['runs'] if not run.get('related_from') or run['searched']
                                 or search_word_allowed(run['keyword'])]
                for seed in [run for run in state['runs'] if run['keyword'] != '指定链接' and not run.get('related_from')]:
                    if not seed.get('variants_checked'):
                        add(seed, keyword_variants(seed['keyword']))
                        seed['variants_checked'] = True; save()
                    if seed.get('related_checked') or search_paused(): continue
                    if on_progress: on_progress('读取抖音相关搜索：'+seed['keyword'])
                    try:
                        found = related_keywords(seed['keyword'], {run['keyword'] for run in state['runs']})
                    except (OSError, subprocess.TimeoutExpired) as exc:
                        seed['related_error'] = '相关搜索暂不可读：'+type(exc).__name__; save(); continue
                    except MaterialChallenge as exc:
                        seed['related_error'] = str(exc); save(); continue
                    except ValueError as exc:
                        seed['related_error'] = str(exc); save(); continue
                    seed.pop('related_error', None)
                    seed['related_checked'] = True
                    seed['related'] = found
                    add(seed, [v for w in found for v in [w, *keyword_variants(w)]])
                    save()
            runs={run['keyword']:run for run in state['runs'] if not run['searched']}
            def search_word(word):
                if on_progress: on_progress('搜索抖音：'+word)
                return search_material(word,'抖音',limit=None)
            for word,response in search_batch.pending_results(runs,lambda word: None if search_paused() else search_word(word)):
                if response is None: break
                run=runs[word]
                if response.get('error') and response.get('items'):
                    # Verification interrupted deep paging: keep the pages already found for this keyword.
                    run.update(candidates=list(response['items']), found=len(response['items']), searched=True, partial=True)
                if response.get('error'):
                    pending = [x for x in verification_status() if x.get('platform') == '抖音']
                    if pending:
                        state['error'] = response['error']; save(); break
                    # Not a verification (e.g. the search API is throttled): keep this keyword unsearched,
                    # go on with the others, and search it again the next time this batch runs.
                    run['search_error'] = response['error']; save()
                    continue
                run.pop('search_error', None)
                run['candidates'] = list(response.get('items') or [])
                run['found'] = len(response.get('items') or [])
                run['searched'] = True
                state.pop('error', None); save()
            state['phase']='downloading'
            save()
            for run in state['runs']:
                for candidate in run['candidates']:
                    url=str(candidate.get('url') or '')
                    if halt.is_set() or not url or url in prefetched or url in finished:
                        continue
                    title=str(candidate.get('desc') or '')
                    if (str(candidate.get('id') or '') in EXCLUDED_REFERENCE_IDS
                            or source_is_only_excluded(title) or excluded_factory_media('', source_title=title)):
                        receipt={'url':url,'downloads':[],'reason':'作品有已登记的排除证据，或标题只指向不支持的产品'}
                    else:
                        if on_progress: on_progress('下载候选原片：'+url)
                        downloaded=fetch(db,url,settings(db),None)
                        receipt={'url':url,'downloads':downloaded}
                        reference=next((item['id'] for item in downloaded if item.get('id') and
                                        item.get('status') in ('成功','跳过')),None)
                        if reference:
                            receipt['reference']=reference
                        else:
                            receipt['reason']=next((item.get('reason') for item in downloaded if item.get('reason')),
                                                   '没有读到可用原片')
                    with guard:
                        prefetched[url]=receipt
                        run.setdefault('prefetched',[]).append(receipt)
                        save()
                    for other in state['runs']:
                        for item in other['candidates']:
                            if str(item.get('url') or '') == url: submit(other, item)
            for future in futures:
                future.result()
        except BaseException:
            pool.shutdown(wait=True); shared.shutdown(); raise
        pool.shutdown(wait=True)
        if halt.is_set():
            shared.shutdown()
            state.update(phase='funnel_alarm', error=state['funnel_alarm']); save()
            return result()
        state['phase']='processing'
        save()
        try:
            # Pass 2: GPU text cleanup for the queued sources, after the other GPU jobs.
            for number, (run, candidate) in enumerate(waiting, 1):
                yield_to_gpu_jobs(on_progress)
                if on_progress: on_progress(f'显卡去字 {number}/{len(waiting)}：' + str(candidate.get('url')))
                process(run, candidate, False)
                state['gpu_waiting'] = len(waiting) - number; save()
        finally:
            shared.shutdown()
        # The same work found under a second keyword points at the report of its first run.
        for run, url in duplicates:
            if any(x.get('url') == url for x in run['results']): continue
            previous=next((x for prior in state['runs'] if prior is not run for x in prior['results'] if x.get('url')==url),None)
            if previous:
                run['results'].append({'url':url,'downloads':[],'accepted':[],'rejected':[],
                                       'reused_report':previous.get('report_path'),
                                       'reason':'同一批次已处理此作品'})
        save()
        state.pop('gpu_waiting', None)
        unsearched = [run['keyword'] for run in state['runs'] if not run['searched']]
        if search_paused():
            state.update(phase='verification_required', verification_required=True,
                         error='抖音搜索需要人工验证，已找到的作品已下载处理；验证后接着搜 ' + str(len(unsearched)) + ' 个词')
        elif unsearched:
            state.update(phase='search_deferred', verification_required=False,
                         error='、'.join(unsearched) + ' 搜索暂不可用（' + str(runs[unsearched[0]].get('search_error') or '未完成') +
                               '），其余关键词已下载处理；稍后再运行本批次补搜')
        else:
            state.pop('error', None)
            state.update(phase='completed', verification_required=False)
        save()
        return result()
    except MaterialChallenge as exc:
        state.update(phase='verification_required',verification_required=True,error=str(exc));save()
        return result()
    finally: db.close()


class SharedVision:
    """One vision model for a whole batch, shared by its worker threads.

    auto_find closes its model after every source; here that close is a no-op and the server
    stays loaded. It is restarted only with no request in flight: given up to the CPU when another
    job queues for the GPU, and moved back to the GPU once the GPU is free again.
    """
    def __init__(self, factory, check_every=10):
        self.model = factory()
        self.cond = threading.Condition()
        self.active = 0
        self.draining = False
        self.checked = 0.
        self.check_every = check_every

    @property
    def can_caption(self): return self.model.can_caption

    def _should_restart(self):
        from gpu_slot import held_by_other, others_waiting
        vision = getattr(self.model, 'vision', None)
        if vision is None or vision.proc is None or vision.proc.poll() is not None: return False
        if vision.on_gpu: return others_waiting()
        return not held_by_other() and not others_waiting()

    def _restart_locked(self):
        self.draining = True
        try:
            self.cond.wait_for(lambda: self.active == 0)
            self.model.close()
            self.broken = False
        finally:
            self.draining = False
            self.cond.notify_all()

    def caption_shots(self, ref, shots):
        # A failing request must not take the server down under the other threads (2026-12-09: one
        # unreadable frame closed it and every in-flight request was reset, so shots were rejected
        # unseen). Errors go to the caller; the server restarts only once it is idle.
        with self.cond:
            while self.draining: self.cond.wait()
            now = time.monotonic()
            vision = getattr(self.model, 'vision', None)
            dead = vision is not None and vision.proc is not None and vision.proc.poll() is not None
            if getattr(self, 'broken', False) or dead:
                self._restart_locked()
            elif now - self.checked >= self.check_every:
                self.checked = now
                if self._should_restart(): self._restart_locked()
            if hasattr(self.model, 'start_vision'): self.model.start_vision()
            vision = getattr(self.model, 'vision', None)
            self.active += 1
        try:
            if vision is None:
                return self.model.caption_shots(ref, shots)
            try:
                return vision.caption_shots(ref, shots)
            except (TimeoutError, subprocess.TimeoutExpired):
                raise
            except OSError as exc:  # connection reset or server gone: restart when idle
                with self.cond: self.broken = True
                raise ValueError('本机视觉模型连接中断：' + str(exc)) from exc
            except (RuntimeError, KeyError, IndexError, subprocess.SubprocessError) as exc:
                raise ValueError('画面读取失败：' + str(exc)[:200]) from exc
        finally:
            with self.cond:
                self.active -= 1
                self.cond.notify_all()

    def ask(self, *args, **kwargs): return self.model.ask(*args, **kwargs)

    def close(self): pass

    def shutdown(self): self.model.close()


TRANSIENT_DOWNLOAD = ('浏览器档案操作未完成', '浏览器档案暂时不可用')


def transient_download_failure(receipt):
    return not receipt.get('reference') and any(w in str(receipt.get('reason') or '') for w in TRANSIENT_DOWNLOAD)


PURGED_LOG = '无可用镜头已删除.jsonl'
QUARANTINE = '_待删除'
QUARANTINE_DAYS = 14
# Rejections decided by the visual judge; anything else means a shot passed it and was lost later.
JUDGE_REASONS = ('出现拒收场景', '动作不足', '剂型不明', '出现拒收产品', '食品用途未确认', '三帧观察不完整', '画面证据不确定')
FUNNEL_ALARM = int(os.environ.get('MIXCUT_FUNNEL_ALARM') or 10)


def purged_source(db, parent_sha):
    """The ref record of an original that was fully reviewed, had no usable shot and was deleted."""
    row = db.execute('SELECT data FROM refs WHERE id=?', (parent_sha,)).fetchone()
    return (json.loads(row[0]).get('purged_unusable') if row else None) or None


def purge_unusable_source(db, parent_sha, url, report):
    """Delete an original whose every shot was rejected for a business reason (user rule, 2026-12-08).

    Kept: the ref and link rows plus one log line, so the same work is skipped
    without downloading it again. Nothing is deleted when any shot was accepted,
    when a technical error left a shot unreviewed, or when an earlier run
    registered shots from this original.
    """
    from store import atomic
    if not re.fullmatch(r'[a-f0-9]{64}', str(parent_sha or '')) or report.get('accepted') or report.get('registered_not_used'):
        return None
    rejected = report.get('rejected') or []
    if not rejected or any(x.get('reason') == '技术错误' or 'url' in x for x in rejected):
        return None
    registered = NETWORK / '自动补充' / parent_sha
    if registered.is_dir() and any(registered.rglob('*.mp4')):
        return None
    run_dir = Path(report['report_path']).parent
    # 2026-12-09 (user): nothing is deleted outright any more. The original and its split shots move
    # to the archive drive's 待删除 folder for 14 days; deleting them is a separate, later step.
    hold = ARCHIVE / QUARANTINE / parent_sha
    hold.mkdir(parents=True, exist_ok=True)
    removed = []
    for path in (ARCHIVE / (parent_sha + '.mp4'), DATA / 'benchmark_inbox' / (parent_sha + '.mp4')):
        if path.is_file():
            target = hold / (path.parent.name + '-' + path.name)
            shutil.move(str(path), str(target)); removed.append(str(path) + ' -> ' + str(target))
    split = run_dir / parent_sha
    if split.is_dir() and split.parent.parent == DATA / '自动补素材':
        target = hold / 'shots'
        shutil.move(str(split), str(target)); removed.append(str(split) + ' -> ' + str(target))
    reasons = {}
    for item in rejected:
        reasons[item.get('reason') or '未说明'] = reasons.get(item.get('reason') or '未说明', 0) + 1
    now = datetime.now(timezone.utc)
    note = {'at': now.isoformat(timespec='seconds'), 'url': url, 'shots': len(rejected),
            'reasons': reasons, 'removed': removed, 'quarantine': str(hold),
            'delete_after': (now + timedelta(days=QUARANTINE_DAYS)).isoformat(timespec='seconds')}
    row = db.execute('SELECT data FROM refs WHERE id=?', (parent_sha,)).fetchone()
    if row:
        record = json.loads(row[0]); record.update(purged_unusable=note, reference_purpose='补镜')
        with db: db.execute('UPDATE refs SET data=? WHERE id=?', (json.dumps(record, ensure_ascii=False), parent_sha))
    folder = DATA / '补素材批次'; folder.mkdir(parents=True, exist_ok=True)
    with (folder / PURGED_LOG).open('a', encoding='utf-8') as log:
        log.write(json.dumps({'sha256': parent_sha, **note}, ensure_ascii=False) + chr(10))
    return note


@contextmanager
def _batch_lock(job_id):
    """Serialize acquisition across jobs, including checkpoint reads and writes."""
    root = DATA / '补素材批次'
    root.mkdir(parents=True, exist_ok=True)
    with (root / '.acquisition.lock').open('a+b') as lock:
        lock.seek(0, 2)
        if not lock.tell(): lock.write(b'0'); lock.flush()
        lock.seek(0)
        if os.name == 'nt':
            import msvcrt
            try: msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc: raise RuntimeError('该补素材任务正在运行') from exc
        else:
            import fcntl
            try: fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc: raise RuntimeError('该补素材任务正在运行') from exc
        try: yield
        finally:
            lock.seek(0)
            if os.name == 'nt': msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
            else: fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def replenish_batch(*, keywords=(), links=(), job_id=None, keyword_document=False, on_progress=None):
    job_id = str(job_id or uuid.uuid4().hex)
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,120}', job_id): raise ValueError('任务编号无效')
    with _batch_lock(job_id):
        smoke = smoke_gate(on_progress=on_progress)
        if smoke is not None and not smoke['ok']:
            return {'job_id':job_id, 'phase':'smoke_failed', 'smoke':smoke,
                    'error':'试跑只有 %d/%d 个镜头入库（至少 %d 个），批次没有开始。%s' % (
                        smoke['passed'], smoke['total'], smoke['min_pass'], smoke['summary'])}
        return _replenish_batch(keywords=keywords, links=links, job_id=job_id,
                                keyword_document=keyword_document, on_progress=on_progress)


# Smoke test (2026-12-09, user): a fixed set of shots that must get through the real intake path
# (visual judge, text cleanup, post-cleanup checks) before any batch starts. It runs once per version
# of the judging and cleanup code, in parallel on one shared model, and is skipped only when the
# set is not installed (unit tests patch DATA to an empty folder).
SMOKE_DIR = '补素材试跑'
SMOKE_CODE = ('network_shots.py', 'factory_product_scope.py', 'shot_cleanup.py', 'source_caption_guard.py',
              'benchmark_vision.py', 'vsr_inpaint.py', 'graphic_overlay.py', 'model.py', 'factory_replenish.py')


def smoke_code_version():
    import hashlib
    digest = hashlib.sha256()
    here = Path(__file__).resolve().parent
    for name in SMOKE_CODE:
        file = here / name
        digest.update(name.encode() + b'|' + (file.read_bytes() if file.is_file() else b''))
    return digest.hexdigest()[:16]


def smoke_test(*, on_progress=None, workers=None):
    """Run every smoke shot through vet_production_shot in parallel; nothing is registered."""
    from concurrent.futures import ThreadPoolExecutor
    from network_shots import ShotReviewError, vet_production_shot
    from shot_cleanup import probe
    from store import atomic
    root = DATA / SMOKE_DIR
    manifest = json.loads((root / '试跑镜头.json').read_text('utf-8-sig'))
    workers = max(1, int(workers or os.environ.get('MIXCUT_REPLENISH_WORKERS') or 4))
    run_dir = root / 'runs' / datetime.now().strftime('%Y%m%d-%H%M%S')
    run_dir.mkdir(parents=True, exist_ok=True)
    shared = SharedVision(lambda: Model(cpu_when_busy=True, parallel=workers))
    def one(entry):
        file = root / '镜头' / entry['name']
        started = time.monotonic()
        row = {'name':entry['name'], 'kind':entry.get('kind'), 'stage':entry.get('stage')}
        try:
            if sha(file) != entry['sha256']: raise ValueError('试跑镜头指纹不符')
            info = probe(file)
            item = {'id':entry['sha256']+'@0', 'file':str(file), 'sha':entry['sha256'], 'start':0., 'end':float(info['duration']),
                    'text':'食品工厂', 'origin':'external', 'factory_context':None, 'original_size':[info['width'], info['height']]}
            verified, proof, _ = vet_production_shot(item, run_dir / entry['name'].rsplit('.', 1)[0], query='食品工厂',
                                                     shared_model=shared)
            row.update(ok=True, result=verified['file'], cleanup=proof.get('classification'))
        except ShotReviewError as exc:
            row.update(ok=False, reason=exc.reason, detail=str(exc.detail or '')[-300:])
        except Exception as exc:
            row.update(ok=False, reason='技术错误', detail=(type(exc).__name__ + ': ' + str(exc))[-300:])
        row['seconds'] = round(time.monotonic() - started, 1)
        if on_progress: on_progress('试跑 %s：%s' % (entry['name'], '入库' if row['ok'] else row['reason']))
        return row
    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            rows = list(pool.map(one, manifest['items']))
    finally:
        shared.shutdown()
    passed = sum(r['ok'] for r in rows)
    losses = {}
    for r in rows:
        if not r['ok']: losses[r['reason']] = losses.get(r['reason'], 0) + 1
    report = {'at':datetime.now(timezone.utc).isoformat(timespec='seconds'), 'code_version':smoke_code_version(),
              'passed':passed, 'total':len(rows), 'min_pass':int(manifest.get('min_pass') or 8), 'rows':rows,
              'summary':('没过的原因：' + '；'.join('%s（%d）' % kv for kv in losses.items())) if losses else '全部通过'}
    report['ok'] = passed >= report['min_pass']
    atomic(run_dir / '试跑结果.json', json.dumps(report, ensure_ascii=False, indent=2))
    atomic(root / '最近一次.json', json.dumps({**report, 'run_dir':str(run_dir)}, ensure_ascii=False, indent=2))
    if on_progress: on_progress('试跑结果：%d/%d 入库。%s' % (passed, len(rows), report['summary']))
    return report


def smoke_gate(*, on_progress=None):
    """The smoke report for the current code, running the smoke test when there is none."""
    root = DATA / SMOKE_DIR
    if not (root / '试跑镜头.json').is_file(): return None
    last = root / '最近一次.json'
    if last.is_file():
        report = json.loads(last.read_text('utf-8-sig'))
        if report.get('code_version') == smoke_code_version() and report.get('ok'): return report
    return smoke_test(on_progress=on_progress)



def recheck_downloaded(*, url, source_sha, description='', factory_context=None, on_progress=None):
    """Reprocess an already downloaded original using the current scene policy."""
    from downloads import platform
    if platform(url) != '抖音' or not re.fullmatch(r'[a-f0-9]{64}', str(source_sha)):
        raise ValueError('须提供抖音来源链接及已下载原片 SHA')
    source = DATA / 'benchmark_inbox' / (source_sha + '.mp4')
    archive = ARCHIVE / (source_sha + '.mp4')
    if not any(p.is_file() and sha(p) == source_sha for p in (source, archive)):
        raise ValueError('已下载原片不存在或指纹不符，不重新下载')
    candidate = {'url':url, 'desc':description, 'factory_context':factory_context}
    def saved_search(keyword, platform):
        return {'items':[candidate] if platform == '抖音' else [], 'error':None}
    db=connect()
    try:
        # This job has no network work. auto_find locks the original and the
        # registry separately, allowing ordinary keyword searches to continue.
        return auto_find(db, description or '食品工厂生产', .8, search_fn=saved_search,
                         model_factory=Model, on_progress=on_progress, collect_all=True,
                         archive_original=True, downloaded_sources={url:source_sha})
    finally: db.close()


def resume_manual_batches():
    """Resume at most one previously paused manual batch once verification clears."""
    from material_search import verification_status
    if any(x.get('platform') == '抖音' for x in verification_status()): return None
    folder = DATA / '补素材批次'
    for path in sorted(folder.glob('*.json'), key=lambda p: p.stat().st_mtime):
        try:
            state = json.loads(path.read_text('utf-8-sig'))
            job = str(state['job_id'])
            if job.startswith('render-') or state.get('phase') != 'verification_required': continue
            request = state['request']
            return replenish_batch(job_id=job, **request)
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return None

