"""Observed local food-footage descriptions, keyed by content and interval."""
from runtime_paths import path as runtime_path
import json
import sqlite3
from pathlib import Path
from store import DATA, sha

INDEX = DATA / '本地素材画面观察.sqlite3'

def connect():
    DATA.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(INDEX, timeout=30)
    db.execute('PRAGMA journal_mode=WAL')
    db.execute('''CREATE TABLE IF NOT EXISTS observations
        (sha TEXT NOT NULL, start REAL NOT NULL, end REAL NOT NULL, path TEXT NOT NULL,
         source_kind TEXT NOT NULL, previous_description TEXT NOT NULL DEFAULT '',
         frames_json TEXT NOT NULL DEFAULT '[]', status TEXT NOT NULL DEFAULT 'pending',
         reason TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL DEFAULT '',
         PRIMARY KEY(sha,start,end))''')
    db.execute('CREATE TABLE IF NOT EXISTS aliases (sha TEXT NOT NULL,path TEXT NOT NULL,PRIMARY KEY(sha,path))')
    db.execute('CREATE TABLE IF NOT EXISTS legacy_captions (sha TEXT PRIMARY KEY,text TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS verified_windows (sha TEXT NOT NULL,start REAL NOT NULL,end REAL NOT NULL,evidence TEXT NOT NULL,evidence_sha TEXT NOT NULL,PRIMARY KEY(sha,start,end))')
    db.execute('CREATE TABLE IF NOT EXISTS rejected_windows (sha TEXT NOT NULL,source_file TEXT NOT NULL,crop_json TEXT NOT NULL,reason TEXT NOT NULL,evidence TEXT NOT NULL,PRIMARY KEY(sha,source_file,crop_json))')
    db.execute('CREATE TABLE IF NOT EXISTS rejected_intervals (sha TEXT NOT NULL,start REAL NOT NULL,end REAL NOT NULL,reason TEXT NOT NULL,evidence TEXT NOT NULL,evidence_sha256 TEXT NOT NULL,PRIMARY KEY(sha,start,end))')
    columns={x[1] for x in db.execute('PRAGMA table_info(observations)')}
    if 'classification_json' not in columns:
        db.execute("ALTER TABLE observations ADD COLUMN classification_json TEXT NOT NULL DEFAULT '{}'")
    db.commit()
    return db

def lookup(path_or_sha):
    """Resolve any inventoried file alias or SHA to its preserved observations."""
    key=str(path_or_sha)
    with connect() as db:
        row=db.execute('SELECT sha FROM aliases WHERE path=?',(key,)).fetchone()
        if not row and (':' in key or '/' in key or '\\' in key):
            row=db.execute('SELECT sha FROM aliases WHERE path=?',(str(Path(key).resolve()),)).fetchone()
        digest=row[0] if row else key.lower()
        result=[]
        for sha_value,start,end,path,kind,previous,frames,status,reason,updated,classification in db.execute(
            'SELECT sha,start,end,path,source_kind,previous_description,frames_json,status,reason,updated_at,classification_json FROM observations WHERE sha=?',(digest,)):
            legacy=db.execute('SELECT text FROM legacy_captions WHERE sha=?',(sha_value,)).fetchone()
            rejected=[{'file':x[0],'crop':json.loads(x[1]),'reason':x[2],'evidence':x[3]} for x in db.execute('SELECT source_file,crop_json,reason,evidence FROM rejected_windows WHERE sha=?',(sha_value,))]
            result.append({'sha':sha_value,'start':start,'end':end,'file':path,'source_kind':kind,
                'previous_description':previous,'legacy_description':legacy[0] if legacy else None,
                'visual_frames':json.loads(frames),'status':status,'reason':reason,
                'classification':json.loads(classification),'rejected_windows':rejected,'updated_at':updated})
        return result

def discover_owned(db, cfg):
    """Discover new files recursively; unreviewed footage remains pending.

    Discovery never grants visual or caption clearance. The existing visual
    batch and reviewed-window checks continue to gate executable candidates.
    """
    from matching import import_owned, verified_hash
    from benchmarks import VIDEO
    from owned_auto_ingest import OWN as root, enqueue, launch, requeue_outdated
    known={str(Path(path).resolve()).casefold(): digest for path,digest in db.execute('SELECT path,sha FROM owned')}
    added=[]
    if not root.is_dir(): return added
    for path in root.rglob('*'):
        if not path.is_file() or path.suffix.lower() not in VIDEO or any(part in ('本地自动入库','本地干净候选','已审衍生') for part in path.relative_to(root).parts): continue
        digest=verified_hash(db,path)
        key=str(path.resolve()).casefold()
        if known.get(key)==digest: continue
        if key in known:
            db.execute('DELETE FROM owned WHERE path=? AND sha=?',(str(path),known[key]))
        db.commit()
        if db.execute('SELECT 1 FROM owned WHERE sha=?',(digest,)).fetchone():
            with connect() as index:
                index.execute('INSERT OR IGNORE INTO aliases VALUES (?,?)',(digest,str(path)))
                index.commit()
            known[str(path.resolve()).casefold()]=digest
            continue
        result=import_owned(db,[path],'工艺','自有工厂新增素材；画面和文字待核',cfg)
        if not result or result[0]['status']!='成功': continue
        row=db.execute('SELECT duration FROM owned WHERE sha=? AND bucket=?',(digest,'工艺')).fetchone()
        if not row: continue
        with connect() as index:
            index.execute("INSERT OR IGNORE INTO observations(sha,start,end,path,source_kind,previous_description,status) VALUES(?,?,?,?,?,?,?)",
                          (digest,0.,float(row[0]),str(path),'owned','','pending'))
            index.execute('INSERT OR IGNORE INTO aliases VALUES (?,?)',(digest,str(path)))
            index.commit()
        known[str(path.resolve()).casefold()]=digest;added.append(str(path))
        enqueue(path,digest,float(row[0]))
    # Include sources recorded by an earlier release, without resetting any
    # already-reviewed window or admitting a pending item to selection.
    with connect() as index:
        pending=index.execute("SELECT o.sha,o.path,o.end FROM observations o WHERE o.source_kind='owned' AND o.status='pending' AND NOT EXISTS (SELECT 1 FROM observations done WHERE done.sha=o.sha AND done.status IN ('observed','existing_verified'))").fetchall()
    for digest,path,duration in pending:
        p=Path(path)
        if p.is_file() and p.resolve().is_relative_to(root) and not any(x in p.parts for x in ('本地自动入库','本地干净候选','已审衍生')):
            enqueue(p,digest,duration)
    requeue_outdated()
    launch()
    return added

def _refresh_effect_authority(current):
    """Recognize user-supplied effects while preserving prior exclusions."""
    import array, math, subprocess
    from factory_replenish import _registration_lock
    from store import BIN, atomic
    authority = DATA / '特效音分类.json'
    if not authority.is_file():
        raise FileNotFoundError('特效音分类记录缺失：' + str(authority))
    with _registration_lock():
        doc = json.loads(authority.read_text('utf-8-sig'))
        rows = doc['items']
        by_path = {str(Path(x['file']).resolve()).casefold(): x for x in rows}
        live = {str(Path(p).resolve()).casefold(): (p, digest) for p, category, digest, _, _ in current if category == 'effects'}
        skipped = []
        for key, row in by_path.items():
            if key not in live or live[key][1] != row.get('sha256'):
                if '_inventory_previous_eligible' not in row:
                    row['_inventory_previous_eligible'] = bool(row.get('production_eligible'))
                row['production_eligible'] = False
                row['_inventory_missing'] = True
                skipped.append({'file':row['file'], 'reason':'文件缺失或内容变化，保留原审核记录'})
            elif row.pop('_inventory_missing', False):
                row['production_eligible'] = row.pop('_inventory_previous_eligible', False)
        for key, (name, digest) in live.items():
            row = by_path.get(key)
            if row and row.get('sha256') == digest:
                if row.get('manual_disabled') or row.get('verified_exclusion') or not row.get('production_eligible'):
                    skipped.append({'file':name,'reason':row.get('verified_exclusion') or ('人工停用' if row.get('manual_disabled') else '原分类不可用')})
                continue
            # Identity-level exclusions survive a rename or duplicate.
            prior = next((x for x in rows if x.get('sha256') == digest and (x.get('manual_disabled') or x.get('verified_exclusion'))), None)
            if prior:
                skipped.append({'file':name, 'reason':prior.get('verified_exclusion') or '人工停用'})
                continue
            # A replacement must not inherit an old file's classification or approval.
            try:
                raw=subprocess.check_output([str(runtime_path('ffmpeg')),'-nostdin','-v','error','-i',name,'-ac','1','-ar','8000','-f','f32le','-'],timeout=120,stderr=subprocess.PIPE)
                samples=array.array('f');samples.frombytes(raw)
                if not samples or len(samples)>8000*60: raise ValueError('无法解码或时长超过一分钟')
                duration=len(samples)/8000
                peak=max(range(len(samples)),key=lambda i:abs(samples[i]))/8000
                if not math.isfinite(peak) or max(abs(x) for x in samples)<1e-7: raise ValueError('静音或音频数据异常')
                category='空气过渡' if duration>2 else ('短敲击' if duration<.9 or peak<.08 else '轻叮')
                row={'file':name,'sha256':digest,'duration_seconds':round(duration,3),'signal_peak_time_seconds':round(peak,3),'classification':category,'production_eligible':True,'selection_reason':'用户素材按实测时长与峰值形状分类，待用户复听','evidence':{'method':'ffmpeg 解码；实测时长和峰值位置，不推断声源'}}
                rows.append(row)
            except (OSError,ValueError,subprocess.SubprocessError) as exc:
                skipped.append({'file':name,'reason':str(exc) or type(exc).__name__})
        atomic(authority,json.dumps(doc,ensure_ascii=False,indent=2))
    return skipped

def refresh_assets(db, cfg):
    """Incrementally inventory library files; review gates remain authoritative.

    Missing roots abort rather than making a disconnected drive look empty.
    Fingerprints are cached by path, size and nanosecond modification time.
    """
    import os
    from contextlib import closing
    from benchmarks import VIDEO
    from matching import verified_hash
    from owned_auto_ingest import OWN
    from shot_cleanup import POLICY
    library = Path(os.environ.get('MIXCUT_MEDIA_LIBRARY', str(runtime_path('media_library')))).resolve()
    music = Path(os.environ.get('MIXCUT_BGM_ROOT', str(library / '配乐' / 'bgm'))).resolve()
    effects = Path(os.environ.get('MIXCUT_EFFECT_ROOT', str(library / '特效音'))).resolve()
    warehouse = Path(os.environ.get('MIXCUT_WAREHOUSE_ROOT', str(library / '保税仓素材'))).resolve()
    roots = {'factory': OWN, 'warehouse': warehouse, 'bgm': music, 'effects': effects}
    for category, dirname in (('network','网络素材（抖音）'),('douyin_bgm','配乐（抖音）')):
        path = library / dirname
        if path.is_dir():
            roots[category] = path
    for root in roots.values():
        if not root.is_dir():
            raise FileNotFoundError('素材目录不可访问，未更新库存：' + str(root))
    audio_ext = {'.mp3', '.m4a', '.wav', '.aac', '.flac', '.ogg'}
    candidates = []
    for category, root in roots.items():
        allowed = VIDEO if category in ('factory', 'warehouse','network') else audio_ext
        for path in root.rglob('*'):
            if path.is_file() and path.suffix.lower() in allowed:
                if category in ('factory','warehouse') and any(x in path.relative_to(root).parts for x in ('本地自动入库','本地干净候选','已审衍生')):
                    continue
                candidates.append((category, path.resolve()))
    # Build the replacement snapshot before touching the durable inventory.
    current = []
    for category, path in candidates:
        st = path.stat()
        current.append((str(path), category, verified_hash(db, path), st.st_size, st.st_mtime_ns))
    db.commit()
    with closing(connect()) as index:
        index.execute('CREATE TABLE IF NOT EXISTS asset_inventory (path TEXT PRIMARY KEY, category TEXT NOT NULL, sha TEXT NOT NULL, size INTEGER NOT NULL, stamp INTEGER NOT NULL)')
        old = {row[0]: row[1:] for row in index.execute('SELECT path,category,sha,size,stamp FROM asset_inventory')}
        now = {row[0]: row[1:] for row in current}
        added = sum(path not in old for path in now)
        changed = sum(path in old and old[path] != value for path, value in now.items())
        removed = sum(path not in now for path in old)
        with index:
            index.execute('DELETE FROM asset_inventory')
            index.executemany('INSERT INTO asset_inventory VALUES(?,?,?,?,?)', current)
    effect_skipped = _refresh_effect_authority(current)
    added_owned = discover_owned(db, cfg)
    report_file = DATA/'保税仓逐镜核查.json'
    try:
        warehouse_results = {row['source']:row for row in json.loads(report_file.read_text(encoding='utf-8-sig'))}
    except (OSError,ValueError,KeyError,TypeError):
        warehouse_results = {}
    warehouse_pending = []
    for path, category, digest, _, _ in current:
        if category != 'warehouse':
            continue
        evidence = warehouse_results.get(path,{})
        previous_digest = old.get(path,(None,None))[1]
        if (evidence.get('source_sha256',previous_digest if evidence else None) != digest
                or evidence.get('policy') != POLICY):
            warehouse_pending.append(Path(path))
    if warehouse_pending:
        from warehouse_review import review
        try:
            review(warehouse_pending, wait_seconds=0)
        except TimeoutError:
            pass
        else:
            warehouse_pending = []
    result = {'counts': {category: sum(row[1] == category for row in current) for category in roots},
            'added': added, 'changed': changed, 'removed': removed, 'new_owned': added_owned, 'effect_skipped': effect_skipped,
            'warehouse_pending': [str(path) for path in warehouse_pending]}
    with (DATA/'素材库刷新日志.jsonl').open('a',encoding='utf8') as log:
        log.write(json.dumps({'at':__import__('time').time(),**result},ensure_ascii=False)+'\n')
    return result

def register_verified_clean(item):
    """Register independently measured clean local output without rewriting its source."""
    import hashlib, subprocess
    from store import BIN, atomic
    from factory_product_scope import eligible, classify_frames
    from factory_replenish import _registration_lock
    from source_caption_guard import verify_auto_cleanup
    from v2_video import _parent_source
    source=Path(item['source']).resolve(); output=Path(item['file']).resolve()
    if not source.is_file() or sha(source)!=item['source_sha256'] or not output.is_file() or sha(output)!=item['sha256']:
        raise ValueError('源片或清洁片 SHA 不一致')
    parent,offset=_parent_source(source,item['source_sha256'])
    if parent!=item['parent_sha256'] or abs(offset-float(item['parent_start']))>.011:
        raise ValueError('父素材 SHA 或起点不一致')
    clean=item['cleanup'];verify_auto_cleanup(output,clean)
    visual=item['visual'];frames=item['visual_frames']
    if len(frames)!=3 or len(visual.get('answers',[]))!=3:
        raise ValueError('三帧食品视觉证明不完整')
    for x,t,a in zip(frames,visual['frames'],visual['answers']):
        if abs(float(x['seconds'])-float(t))>.001 or x['text']!=a:raise ValueError('三帧观察内容或时间不一致')
        image=subprocess.check_output([str(runtime_path('ffmpeg')),'-nostdin','-v','error','-ss',str(t),'-i',str(output),'-frames:v','1','-vf','scale=384:384:force_original_aspect_ratio=decrease','-f','image2pipe','-c:v','mjpeg','-'],stderr=subprocess.PIPE,timeout=60)
        if hashlib.sha256(image).hexdigest()!=x['frame_sha256']:raise ValueError('三帧实际图像 SHA 不一致')
    inventory_path=DATA/'食品生产素材内容核查.json'
    with _registration_lock():
        inventory=json.loads(inventory_path.read_text('utf-8-sig'))
        registered_source=item.get('original_source_sha256') or item['source_sha256']
        if item.get('original_source_sha256'):
            prior=Path(item['original_source']).resolve()
            if not prior.is_file() or sha(prior)!=registered_source:
                raise ValueError('截窗上游原始镜头 SHA 不一致')
        original=next((x for x in inventory['items'] if x.get('sha256')==registered_source and eligible(x)),None)
        if not original:raise ValueError('源片不在已核食品范围')
        if not classify_frames(visual['answers'], factory_context=original.get('factory_context'))['eligible']:
            raise ValueError('三帧食品视觉证明不符合现行范围')
        duration=float(item['duration'])
        entry={**original,'file':str(output),'sha256':item['sha256'],'start':0.,'end':duration,
               'original_sha256':parent,'original_offset':offset,'reviewed':False,
               'automatic_verification':{'visual':visual,'cleanup':clean}}
        if not eligible(entry):raise ValueError('现行食品/清理检查未通过')
        if not any(x.get('sha256')==entry['sha256'] for x in inventory['items']):
            inventory['items'].append(entry);atomic(inventory_path,json.dumps(inventory,ensure_ascii=False,indent=2))
    side={'file':str(output),'sha256':item['sha256'],'source':str(source),
          'source_sha256':item['source_sha256'],'source_start_seconds':0.,'source_end_seconds':duration}
    atomic(output.with_name(output.stem+'来源.json'),json.dumps(side,ensure_ascii=False,indent=2))
    from visual_semantics import extract
    description={**extract('；'.join(x['text'] for x in frames)),
                 'scope':'适用','use':'可用','reason':'双 OCR、视觉和输出指纹均已核验'}
    kind='owned' if source.is_relative_to(Path(str(runtime_path('media_library') / '万物荟工厂')).resolve()) else 'external'
    with connect() as db:
        db.execute('INSERT OR REPLACE INTO observations(sha,start,end,path,source_kind,previous_description,frames_json,status,reason,updated_at,classification_json) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                   (item['sha256'],0.,duration,str(output),kind,original.get('description',''),json.dumps(frames,ensure_ascii=False),'observed','',str(__import__('time').time()),json.dumps(description,ensure_ascii=False)))
        db.execute('INSERT OR IGNORE INTO aliases VALUES (?,?)',(item['sha256'],str(output)));db.commit()
    return entry

def is_library_footage(file, source_kind):
    from owned_auto_ingest import OWN
    library = Path(str(runtime_path('media_library'))).resolve()
    file = Path(file).resolve()
    if not file.is_relative_to(library) or file.suffix.lower() not in ('.mp4','.mov','.m4v','.mkv','.webm','.avi','.mts','.m2ts'):
        return False
    if source_kind == 'owned':
        return file.is_relative_to(OWN.resolve())
    if source_kind == 'warehouse':
        return file.is_relative_to((library / '保税仓素材').resolve())
    if source_kind == 'external':
        return file.relative_to(library).parts[0].startswith('网络素材')
    return False


def verified_warehouse_window(file, digest, start, end):
    """Return a source-bound warehouse review covering the selected interval."""
    from source_caption_guard import verify_auto_cleanup
    file = Path(file).resolve()
    if not is_library_footage(file, 'warehouse') or not file.is_file() or sha(file) != str(digest).lower():
        raise ValueError('保税仓素材路径或指纹不符')
    start, end = float(start), float(end)
    if start < 0 or end <= start:
        raise ValueError('保税仓素材时间区间无效')
    with connect() as db:
        proofs = db.execute(
            'SELECT start,end,evidence,evidence_sha FROM verified_windows WHERE sha=? AND start<=? AND end>=? ORDER BY start DESC',
            (str(digest).lower(),start+.001,end-.001)).fetchall()
    for proof_start,proof_end,evidence_path,evidence_sha in proofs:
        try:
            evidence = Path(evidence_path)
            if not evidence.is_file() or sha(evidence) != evidence_sha:
                continue
            doc = json.loads(evidence.read_text('utf8'))
            if doc.get('source_kind') != 'warehouse' or doc.get('sha256') != str(digest).lower():
                continue
            verify_auto_cleanup(file,doc['cleanup'])
            return {'file':str(file),'sha256':str(digest).lower(),'start':start,'end':end,
                    'reviewed_start':proof_start,'reviewed_end':proof_end,
                    'evidence_file':str(evidence),'evidence_sha256':evidence_sha,
                    'cleanup':doc['cleanup'],'source':doc.get('source'),
                    'source_sha256':doc.get('source_sha256')}
        except (TypeError,KeyError,OSError,ValueError):
            continue
    raise ValueError('保税仓素材缺少覆盖所选时间的清理与画面核验证据')


def local_visual_catalog(db, cfg):
    """Return only actual three-frame observations with current cleanup proof.

    This is a candidate index, not a substitute for final film quality control.
    Missing or stale subtitle-cleanup evidence fails closed.
    """
    from matching import catalog, excluded_factory_media
    from factory_product_scope import classification_for_item, classify_scene, eligible
    from source_caption_guard import apply_reviewed_crop
    from store import BIN
    from visual_semantics import extract
    import subprocess
    discover_owned(db,cfg)
    food_path=DATA/'食品生产素材内容核查.json'
    try:
        rows=json.loads(food_path.read_text('utf-8-sig')).get('items',[])
    except (OSError,ValueError,TypeError): return {}
    by_sha={str(x.get('sha256','')).lower():x for x in rows if isinstance(x,dict) and eligible(x)}
    own=catalog(db,cfg,include_ungrouped=True)
    from owned_auto_ingest import OWN
    own_sha={v['sha'].lower():v for v in own.values() if Path(v['file']).resolve().is_relative_to(OWN)}
    result={}
    parent_cache={}
    with connect() as index:
        rejected={}
        for blocked_sha,a,b in index.execute('SELECT sha,start,end FROM rejected_intervals'):
            rejected.setdefault(blocked_sha.lower(),[]).append((a,b))
        for digest,start,end,path,kind,previous,raw,status,reason,_ in index.execute("SELECT sha,start,end,path,source_kind,previous_description,frames_json,status,reason,updated_at FROM observations WHERE status IN ('observed','existing_verified')"):
            file=Path(path)
            if not is_library_footage(file,kind) or not file.is_file() or sha(file)!=digest or excluded_factory_media(file,digest): continue
            if any(start < b and a < end for a,b in rejected.get(digest.lower(),())): continue
            if rejected:
                try:
                    from v2_video import _parent_source
                    if digest not in parent_cache: parent_cache[digest]=_parent_source(file,digest)
                    parent,offset=parent_cache[digest]
                    if any(offset+start < b and a < offset+end for a,b in rejected.get(parent.lower(),())): continue
                except (OSError,ValueError,KeyError,TypeError):
                    continue  # Unverifiable provenance must not bypass exclusions.
            try: frames=json.loads(raw)
            except ValueError: continue
            row=by_sha.get(digest)
            if status=='existing_verified' and not frames and row:
                saved=(row.get('automatic_verification') or {}).get('visual') or {}
                stamps=saved.get('frames') or [];answers=saved.get('answers') or []
                if len(stamps)==len(answers)==3:
                    for second,answer in zip(stamps,answers):
                        try:
                            image=subprocess.check_output([str(runtime_path('ffmpeg')),'-nostdin','-v','error','-ss',str(second),'-i',str(file),'-frames:v','1','-vf','scale=384:384:force_original_aspect_ratio=decrease','-f','image2pipe','-c:v','mjpeg','-'],stderr=subprocess.PIPE,timeout=60)
                            import hashlib
                            frames.append({'seconds':second,'text':answer,'frame_sha256':hashlib.sha256(image).hexdigest(),'question':saved.get('question','')})
                        except (OSError,subprocess.SubprocessError):frames=[];break
            if len(frames)!=3 or any(not x.get('text') or not x.get('frame_sha256') or not start<=float(x.get('seconds',-1))<=end for x in frames): continue
            positive=extract('；'.join(x['text'] for x in frames))
            if kind == 'warehouse':
                if not any(word in positive['positive_description'] for word in ('仓库','仓储','货架','货物','纸箱','堆放','搬运','叉车','集装箱')): continue
            elif not positive['verified_objects']: continue
            # Current automatic-cleanup proof is necessary for external footage.
            # Own footage without a corresponding actual clean-up proof is not
            # falsely labelled as caption-free; the full QC remains mandatory.
            cleanup=(row or {}).get('automatic_verification',{}).get('cleanup',{})
            warehouse_review = None
            if kind == 'warehouse':
                try:
                    warehouse_review=verified_warehouse_window(file,digest,start,end)
                    cleanup=warehouse_review['cleanup']
                except (TypeError,KeyError,OSError,ValueError):
                    continue
            reviewed_crop=None
            if not cleanup:
                try:
                    proof=index.execute('SELECT evidence,evidence_sha FROM verified_windows WHERE sha=? AND start=? AND end=?',(digest,start,end)).fetchone()
                    if proof and kind=='owned':
                        evidence=Path(proof[0])
                        if not evidence.is_file() or sha(evidence)!=proof[1]:raise ValueError('窗口证据已变化')
                        doc=json.loads(evidence.read_text('utf8'))
                        if doc.get('sha256')!=digest or doc.get('interval')!=[start,end] or not doc.get('passed_existing_qc_threshold'):
                            raise ValueError('窗口证据不匹配')
                        cleanup={'method':'reviewed_physical_source','evidence_file':str(evidence),'evidence_sha256':proof[1],'source_sha256':digest}
                    else:
                        probe=subprocess.run([str(runtime_path('ffprobe')),'-v','error','-select_streams','v:0',
                            '-show_entries','stream=width,height','-of','json',str(file)],capture_output=True,check=True,timeout=30)
                        stream=json.loads(probe.stdout)['streams'][0]
                        reviewed_crop, reviewed = apply_reviewed_crop(digest,stream['width'],stream['height'],start=start,end=end)
                        if not reviewed: continue
                        cleanup={'method':'existing_reviewed_crop_or_interval','record':reviewed,'crop':reviewed_crop}
                except (OSError,ValueError,KeyError,IndexError,subprocess.SubprocessError): continue
            elif kind != 'warehouse' and row is None: continue
            own_source = str(cleanup.get('source_sha256') or digest).lower()
            if kind=='owned' and digest not in own_sha and own_source not in own_sha: continue
            key=f'{digest}@{start:.3f}-{end:.3f}'
            base=own_sha.get(digest,own_sha.get(own_source,{}))
            context=extract(str((row or {}).get('description') or ''))
            labels = classification_for_item(row) if row else {}
            if kind == 'warehouse':
                labels={'dosage_tags':[],'stage_tags':['保税仓'],'process_tags':[]}
            if not labels and kind != 'warehouse':
                labels = classify_scene('；'.join(x['text'] for x in frames),
                                        factory_context=(row or {}).get('factory_context'))
            # Source-level category may establish dosage form, but a historical
            # action label is not repeated unless visible observations agree.
            forms=[x for x in context['dosage_form'] if x!='不确定']
            observed_stages=positive['process']
            agreed=[x for x in context['process'] if x!='不确定' and x in observed_stages]
            verified_context='；'.join(forms+agreed)
            result[key]={'id':key,'file':str(file),'sha':digest,'start':start,'end':end,
                         'groups':base.get('groups',[]),'types':base.get('types',[]),
                         'text':'；'.join(x['text'] for x in frames),'visual_frames':frames,
                         'source_kind':kind,'cleanup':cleanup,'scope_description':previous,
                         'dosage_tags':labels.get('dosage_tags',[]),'stage_tags':labels.get('stage_tags',[]),
                         'process_tags':labels.get('process_tags',[]),
                         'crop':reviewed_crop,'verified_context':verified_context,
                         'positive_description':positive['positive_description'],
                         'verified_objects':positive['verified_objects']}
    return result

def register_reviewed_window(evidence_file):
    """Register a source interval only when all material OCR boxes are covered."""
    from film_qc import _reviewed_physical_region
    from visual_semantics import extract
    evidence=Path(evidence_file).resolve();doc=json.loads(evidence.read_text('utf8'))
    source=Path(doc['file']).resolve();digest=doc['sha256'];start,end=map(float,doc['interval'])
    if not source.is_file() or sha(source)!=digest or not doc.get('passed_existing_qc_threshold'):
        raise ValueError('窗口源 SHA 或已核实体区域不完整')
    times=doc['sample_times']; win=doc['winrt']; paddle=doc['paddle'];frames=doc['visual_frames']
    import math,hashlib,subprocess
    from store import BIN
    count=max(3,math.ceil((end-start)*2))
    if len(times)!=count or len(win)!=len(times) or len(paddle)!=len(times) or len(frames)!=3:
        raise ValueError('窗口抽帧检查不完整')
    if any(abs(float(t)-(start+(end-start)*(i+.5)/count))>.002 for i,t in enumerate(times)):
        raise ValueError('窗口采样未覆盖完整区间')
    for i,t in enumerate(times):
        w=win[i]; boxes=[x['box'] for x in w['lines']]+paddle[i].get('detected_boxes',[])
        for box in boxes:
            if box[2]<20 or box[3]<20:continue
            if not _reviewed_physical_region(source,digest,t,box,w['width'],w['height']):
                raise ValueError('窗口存在未获实体文字证据覆盖的区域')
    if any(not start<=float(x['seconds'])<=end or not x.get('frame_sha256') for x in frames):
        raise ValueError('三帧视觉证据无效')
    for frame in frames:
        image=subprocess.check_output([str(runtime_path('ffmpeg')),'-nostdin','-v','error','-ss',str(frame['seconds']),'-i',str(source),'-frames:v','1','-vf','scale=384:384:force_original_aspect_ratio=decrease','-f','image2pipe','-c:v','mjpeg','-'],stderr=subprocess.PIPE,timeout=60)
        if hashlib.sha256(image).hexdigest()!=frame['frame_sha256']:raise ValueError('窗口三帧图像 SHA 不一致')
    original=json.loads((DATA/'食品生产素材内容核查.json').read_text('utf-8-sig'))['items']
    old=next((x for x in original if x.get('sha256')==digest and x.get('reviewed')),None)
    if not old:raise ValueError('自有食品素材记录缺失')
    positive={**extract('；'.join(x['text'] for x in frames)),
              'scope':'适用','use':'可用','reason':'实际时间窗双OCR与已审实体区域相符'}
    with connect() as db:
        db.execute('INSERT OR REPLACE INTO verified_windows VALUES(?,?,?,?,?)',(digest,start,end,str(evidence),sha(evidence)))
        db.execute('INSERT OR REPLACE INTO observations(sha,start,end,path,source_kind,previous_description,frames_json,status,reason,updated_at,classification_json) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
            (digest,start,end,str(source),'owned',old.get('description',''),json.dumps(frames,ensure_ascii=False),'observed','',str(__import__('time').time()),json.dumps(positive,ensure_ascii=False)))
        db.execute('INSERT OR IGNORE INTO aliases VALUES (?,?)',(digest,str(source)));db.commit()
    return {'sha':digest,'start':start,'end':end,'evidence':str(evidence)}
