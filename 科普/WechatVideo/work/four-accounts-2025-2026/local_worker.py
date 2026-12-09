"""Local-only resumable worker; existing verified producer remains the renderer."""
import argparse,contextlib,datetime,hashlib,json,os,subprocess,sys,time,msvcrt,ctypes,sqlite3,random
from pathlib import Path
import batch,compose_observation as composer, general_observation as general
ROOT=batch.ROOT
FEED_PY=Path(r'F:\codex\CLI-Anything\.venv\Scripts\cli-anything-wechat-public.exe')
FEED=ROOT/'production-feed'/'sources.json'
LOG=ROOT/'production-feed'/'worker-log.jsonl'
STATE=ROOT/'production-feed'/'worker-state.json'

def log(event,**kw):
    row={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'event':event,**kw}
    LOG.parent.mkdir(parents=True,exist_ok=True)
    with LOG.open('a',encoding='utf8') as f:f.write(json.dumps(row,ensure_ascii=False)+'\n')
    print(json.dumps(row,ensure_ascii=False),flush=True)

@contextlib.contextmanager
def slot_lock(slot):
    directory=ROOT/'production-feed'/'slots';directory.mkdir(parents=True,exist_ok=True)
    with (directory/f'{slot}.lock').open('a+b') as f:
        if f.tell()==0:f.write(b'0');f.flush()
        f.seek(0)
        try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:raise ValueError(f'工位 {slot} 已在运行')
        batch.write(directory/f'{slot}.json',{'pid':os.getpid(),'started':datetime.datetime.now(datetime.timezone.utc).isoformat()})
        try:yield
        finally:f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)

def free_memory_gib():
    class M(ctypes.Structure):
        _fields_=[('length',ctypes.c_ulong),('load',ctypes.c_ulong),('total',ctypes.c_ulonglong),('available',ctypes.c_ulonglong),('total_page',ctypes.c_ulonglong),('avail_page',ctypes.c_ulonglong),('total_virtual',ctypes.c_ulonglong),('avail_virtual',ctypes.c_ulonglong),('avail_extended',ctypes.c_ulonglong)]
    m=M();m.length=ctypes.sizeof(M)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):raise OSError('无法读取可用内存')
    return m.available/1024**3

@contextlib.contextmanager
def guardian_lock(slot):
    directory=ROOT/'production-feed'/'slots';directory.mkdir(parents=True,exist_ok=True)
    with (directory/f'{slot}.guardian.lock').open('a+b') as f:
        if f.tell()==0:f.write(b'0');f.flush()
        f.seek(0)
        try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:raise ValueError(f'工位 {slot} 守护者已存在')
        batch.write(directory/f'{slot}.guardian.json',{'pid':os.getpid(),'started':datetime.datetime.now(datetime.timezone.utc).isoformat()})
        try:yield
        finally:f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)

@contextlib.contextmanager
def archive_lock():
    directory=ROOT/'production-feed';directory.mkdir(parents=True,exist_ok=True)
    with (directory/'archive.lock').open('a+b') as f:
        if f.tell()==0:f.write(b'0');f.flush()
        while True:
            f.seek(0)
            try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1);break
            except OSError:time.sleep(2)
        try:yield
        finally:f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)

def local_only():
    # Existing engines and assets are local. Prevent normal HTTP clients from
    # reaching a remote fallback while keeping VoiceStudio loopback available.
    os.environ.update(WW_VIDEO_NVENC='1',WW_LOCAL_DUAL_VOICE='1',WW_COSY_THREADS='6',WW_COSY_LOG_DIR=str(ROOT/'production-feed'/'voice-logs'/str(os.getpid())),HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',HF_DATASETS_OFFLINE='1',
                      HTTP_PROXY='http://127.0.0.1:9',HTTPS_PROXY='http://127.0.0.1:9',
                      ALL_PROXY='http://127.0.0.1:9',NO_PROXY='127.0.0.1,localhost,::1',
                      http_proxy='http://127.0.0.1:9',https_proxy='http://127.0.0.1:9',
                      all_proxy='http://127.0.0.1:9',no_proxy='127.0.0.1,localhost,::1')

def new_drafts_paused():
    marker=ROOT/'production-feed'/'pause-new-drafts'
    if not marker.exists():return False
    try:
        if time.time()-marker.stat().st_mtime>=120 and free_memory_gib()>=6:
            marker.unlink(missing_ok=True);log('new_drafts_resumed',pid=os.getpid());return False
    except OSError:return True
    return True

def feed_sync():
    if not FEED_PY.is_file():raise ValueError('本地 production_feed Python 不存在')
    result=subprocess.run([str(FEED_PY),'--json','feed','sync'],capture_output=True,text=True,encoding='utf8',errors='replace',timeout=60)
    if result.returncode and not ('already running' in result.stderr.lower() and FEED.is_file()):raise ValueError('来源刷新失败：'+result.stderr[-800:])
    data=batch.read(FEED)
    return {x['article_id']:x for x in data['articles']}

def selected_item(x,entry):
    s=entry.get('selected') or {};item=dict(x['source'])
    if entry.get('article_id')!=item['id'] or entry.get('account_key')!=item['account_key'] or entry.get('title')!=item['title']:raise ValueError('生产源与目录身份不一致')
    path=Path(s.get('path') or '')
    if not path.is_file() or batch.digest(path)!=s.get('sha256'):raise ValueError('来源正文不存在或哈希不一致')
    if s.get('kind')=='wechat':
        if not item.get('body_path') or Path(item['body_path']).resolve()!=path.resolve() or batch.q.urlkey(item.get('url'))!=batch.q.urlkey(s.get('source_url')):raise ValueError('微信来源与目录不一致')
        return item
    if s.get('kind')!='author_edition':raise ValueError('未支持的来源类别')
    item.update(body_path=str(path),url=s['source_url'],_source_kind='author_edition',_source_selection=s)
    if not batch.verified_author_edition(item,path):raise ValueError('独立作者版收据或正文不匹配')
    return item

_RULE_CACHE={}
def rule_signature(path):
    path=Path(path)
    try:
        stat=path.stat();stamp=(stat.st_mtime_ns,stat.st_size)
        if _RULE_CACHE.get(str(path),{}).get('stamp')!=stamp:_RULE_CACHE[str(path)]={'stamp':stamp,'sha256':batch.digest(path)}
        return _RULE_CACHE[str(path)]['sha256']
    except OSError:return 'missing'

def fingerprint(x,item):
    ep=Path(x['project']);h=hashlib.sha256()
    plan=ep/'plan.json'
    for p in (Path(item['body_path']),plan,ep/'batch-direction.json',ep/'visual.css'):
        if p.is_file():h.update(batch.digest(p).encode())
    # Re-evaluate a failure when its actual composer, preflight, layout or
    # finish contract changes; unrelated intake/state changes don't reopen it.
    scripts=batch.WECHAT.parent/'.agents/skills/wanwuhui-science-video/scripts'
    rules=[ROOT/'batch.py',ROOT/'worker_qa.py',scripts/'layout.py',scripts/'audio.py',scripts/'finish.py',ROOT/'tools/offline_stills_render.cjs']
    if not plan.is_file():rules += [ROOT/'compose_observation.py',ROOT/'general_observation.py']
    for p in rules:h.update(rule_signature(p).encode())
    return h.hexdigest()

def voice_reservation():
    # No new project waits in a worker when both shared VoiceStudio lanes are
    # occupied. Reservations prevent eight workers racing for the same lane.
    paths=[batch.SCOPE/'voice-slot.lock']
    if free_memory_gib()>=4.5:paths.append(batch.SCOPE/'voice-slot-1.lock')
    directory=ROOT/'production-feed'/'voice-reservations';directory.mkdir(parents=True,exist_ok=True)
    for i,path in enumerate(paths):
        demand=(directory/f'{i}.lock').open('a+b')
        if demand.tell()==0:demand.write(b'0');demand.flush()
        demand.seek(0)
        try:msvcrt.locking(demand.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:demand.close();continue
        with path.open('a+b') as voice:
            if voice.tell()==0:voice.write(b'0');voice.flush()
            voice.seek(0)
            try:msvcrt.locking(voice.fileno(),msvcrt.LK_NBLCK,1)
            except OSError:
                demand.seek(0);msvcrt.locking(demand.fileno(),msvcrt.LK_UNLCK,1);demand.close();continue
            voice.seek(0);msvcrt.locking(voice.fileno(),msvcrt.LK_UNLCK,1)
        return demand
    return None

def release_voice(reservation):
    if reservation and not reservation.closed:
        reservation.seek(0);msvcrt.locking(reservation.fileno(),msvcrt.LK_UNLCK,1);reservation.close()

_PROTECT_CACHE={}
def protected_deliveries(rows):
    # Ledger membership protects against accidental overwrite even if a file
    # later goes missing; valid files are checked against their recorded SHA.
    dbfile=batch.MATRIX/'交付记录.sqlite3';outbox=batch.MATRIX.parent/'矩阵成片'/'02-公众号科普'
    try:
        stat=dbfile.stat();wal=Path(str(dbfile)+'-wal');ws=wal.stat() if wal.exists() else None;cachekey=(stat.st_mtime_ns,stat.st_size,ws.st_mtime_ns if ws else 0,ws.st_size if ws else 0)
        keys=tuple((x['id'],x['account']) for x in rows)
        if (cachekey,keys) in _PROTECT_CACHE:return _PROTECT_CACHE[(cachekey,keys)]
        with sqlite3.connect(dbfile.resolve().as_uri()+'?mode=ro',uri=True,timeout=8) as db:
            records={ident:(name,sha) for ident,name,sha in db.execute("SELECT id,name,sha FROM films WHERE channel='article'")}
    except sqlite3.Error as e:raise ValueError('无法安全读取本地交付账本：'+str(e)) from e
    protected={};valid=0
    for x in rows:
        key=f"单篇/{x['account']}/{x['id']}"
        if key not in records:continue
        name,sha=records[key];path=outbox/name
        ok=Path(name).name==name and path.is_file() and batch.digest(path)==sha
        protected[x['id']]='delivered_verified' if ok else 'delivered_conflict_protected'
        valid+=int(ok)
    if len(_PROTECT_CACHE)>8:_PROTECT_CACHE.clear()
    _PROTECT_CACHE[(cachekey,keys)]=(protected,valid)
    return protected,valid

def run_cycle(args):
    if free_memory_gib()<3.0:
        log('memory_wait',available_gib=round(free_memory_gib(),2),pid=os.getpid());return 'busy'
    try:feed=feed_sync()
    except (OSError,ValueError,KeyError,subprocess.TimeoutExpired) as e:log('feed_error',error=str(e));return 'feed_error'
    claim=None;choice=None;reservation=None
    try:
      with contextlib.nullcontext():
        rows,issues=batch.snapshot();protected,valid=protected_deliveries(rows)
        # Prefer completed films awaiting QA, then projects with reusable takes.
        def priority(x):
            ep=Path(x['project']);return (0 if x['state']=='本批已生成' else (1 if ((ep/'plan.json').is_file() and batch.verified_cached_takes(ep,batch.read(ep/'plan.json'))) else (2 if (ep/'plan.json').is_file() else 3)),x['position_hint'])
        for x in sorted(rows,key=priority):
            if args.id and x['id']!=args.id:continue
            revision=bool(args.revision and args.id==x['id']);repair=bool(args.repair and args.id==x['id']);manual=revision or repair
            if x['id'] in protected and not revision:continue
            if x['position_hint']<args.from_position or x['other'] or (x['state'] in ('已有成片','身份待核') and not revision) or ((Path(x['project'])/'修订中').exists() and not manual):continue
            if revision and not (Path(x['project'])/'视觉修订备份'/'备份记录.json').is_file():continue
            if repair and not (Path(x['project'])/'修订中').exists():continue
            if x['id'] not in feed:continue
            try:item=selected_item(x,feed[x['id']])
            except (ValueError,OSError,KeyError,TypeError):continue
            ep=Path(x['project']);plan=ep/'plan.json';direction=ep/'batch-direction.json'
            if new_drafts_paused() and not plan.exists():continue
            verified=batch.batch_verified(ep,item)
            if verified and (ep/'worker-qa'/'验收.json').is_file():
                qa=batch.read(ep/'worker-qa'/'验收.json')
                if qa.get('filmSHA256')==batch.digest(ep/'成片.mp4') and qa.get('localDelivery') is True:continue
            if plan.exists():
                if not direction.is_file():continue
                d=batch.read(direction)
                if not d.get('sceneEvidence') or not d.get('bodySHA256'):continue
            sig=fingerprint(x,item);sp=ROOT/'production-feed'/'worker-state'/f"{x['id']}.json"
            try:previous=batch.read(sp)
            except (OSError,ValueError):previous={}
            if previous.get('status')=='semantic_deferred' and time.time()<float(previous.get('retry_after') or 0):continue
            if not args.retry and previous.get('fingerprint')==sig and previous.get('status')=='failed' and time.time()<float(previous.get('retry_after') or float('inf')):continue
            cached=False
            if plan.is_file():
                try:cached=batch.verified_cached_takes(ep,batch.read(plan))
                except (OSError,ValueError,KeyError,TypeError):pass
            reservation=None if verified or cached or args.dry_run or revision else voice_reservation()
            prepare_only=False
            if not verified and not cached and not args.dry_run and not revision and reservation is None:
                if plan.exists():continue
                prepare_only=True
            guard=batch.episode_lock(ep)
            try:guard.__enter__()
            except ValueError:release_voice(reservation);reservation=None;continue
            # Claim is per article, then recheck the live ledger and source hash.
            now_protected,_=protected_deliveries([x])
            if x['id'] in now_protected and not revision:
                guard.__exit__(None,None,None);release_voice(reservation);reservation=None;continue
            try:item=selected_item(x,feed[x['id']])
            except (ValueError,OSError,KeyError,TypeError):
                guard.__exit__(None,None,None);release_voice(reservation);reservation=None;continue
            claim=guard;choice=(x,item,ep,sp,verified,prepare_only,revision,repair);break
    except ValueError as e:
        if str(e)=='批量制片已在运行':log('busy',detail='共享选择锁正在使用',pid=os.getpid());return 'busy'
        raise
    if not choice:log('idle',feed_articles=len(feed),protected_deliveries=len(protected),verified_deliveries=valid,pid=os.getpid());return 'idle'
    x,item,ep,sp,verified,prepare_only,revision,repair=choice
    try:
        if not (ep/'plan.json').exists():
            log('phase',id=x['id'],pid=os.getpid(),phase='prepare_materials')
            try:composer.compose(item)
            except ValueError:
                try:composer.compose_nail(item)
                except ValueError:general.compose(item,defer_if_busy=True)
        batch.preflight(ep,item)
        if prepare_only:
            batch.write(sp,{'status':'prepared','fingerprint':fingerprint(x,item)})
            log('plan_prepared',id=x['id'],position=x['position_hint'],pid=os.getpid(),project=str(ep),source_kind=item.get('_source_kind','wechat'))
            return 'done'
        batch.worker_progress=lambda phase:log('phase',id=x['id'],pid=os.getpid(),phase=phase)
        batch.worker_voice_release=lambda:release_voice(reservation)
        log('started',id=x['id'],position=x['position_hint'],title=x['title'],pid=os.getpid(),source_kind=item.get('_source_kind','wechat'),source_url=item['url'],site_date=(item.get('_source_selection') or {}).get('site_date',''),date_precision=x['source'].get('date_precision'))
        if not args.dry_run:
            if revision:batch.rerender_visual(ep,item)
            elif not verified:batch._render_unlocked(ep,item)
            log('phase',id=x['id'],pid=os.getpid(),phase='local_qa')
            import worker_qa
            qa=worker_qa.verify(ep,allow_revision=(revision or repair))
            # delivery and continuous-prefix collection retain existing checks;
            # protect shared local output across concurrent worker processes.
            with archive_lock():
                delivery_env=dict(os.environ)
                if revision or repair:delivery_env['WW_ALLOW_REVISION_ID']=x['id']
                subprocess.run([str(batch.PY),'-X','utf8',str(batch.MATRIX/'delivery.py'),'single',str(ep)],check=True,env=delivery_env)
                qa['localDelivery']=True;batch.write(ep/'worker-qa'/'验收.json',qa)
                if revision or repair:(ep/'修订中').unlink(missing_ok=True)
                subprocess.run([str(batch.PY),'-X','utf8',str(ROOT/'collect_ordered_films.py')],check=True)
                subprocess.run([str(batch.PY),'-X','utf8',str(ROOT/'refresh_article_index.py')],check=True)
        batch.write(sp,{'status':'preflight_ok' if args.dry_run else 'delivered','fingerprint':fingerprint(x,item)})
        log('preflight_ok' if args.dry_run else 'local_delivery_verified_human_review_pending',id=x['id'],pid=os.getpid(),project=str(ep),film_sha256=batch.digest(ep/'成片.mp4') if not args.dry_run else None)
        return 'done'
    except general.SemanticBusy:
        batch.write(sp,{'status':'semantic_deferred','retry_after':time.time()+30})
        log('semantic_deferred',id=x['id'],position=x['position_hint'],pid=os.getpid(),retry_seconds=30)
        return 'deferred'
    except (ValueError,OSError,KeyError,TypeError,subprocess.SubprocessError) as e:
        message=str(e);transient=('HyperFrames 渲染失败' in message or '未生成画面' in message or isinstance(e,subprocess.SubprocessError))
        batch.write(sp,{'status':'failed','fingerprint':fingerprint(x,item),'error':message,'retry_after':time.time()+600 if transient else None})
        log('skipped',id=x['id'],position=x['position_hint'],pid=os.getpid(),error=str(e));return 'blocked'
    finally:
        batch.worker_progress=None;batch.worker_voice_release=None
        release_voice(reservation)
        claim.__exit__(None,None,None)

def main():
    a=argparse.ArgumentParser();a.add_argument('--id');a.add_argument('--watch',action='store_true');a.add_argument('--interval',type=int,default=120);a.add_argument('--dry-run',action='store_true');a.add_argument('--retry',action='store_true');a.add_argument('--from-position',type=int,default=1);a.add_argument('--slot',type=int,choices=range(1,17));a.add_argument('--software-first',action='store_true');a.add_argument('--revision',action='store_true');a.add_argument('--repair',action='store_true');args=a.parse_args()
    if args.interval<60:a.error('轮询间隔至少60秒')
    if args.from_position<1:a.error('起始位置至少为1')
    if (args.revision or args.repair) and not args.id:a.error('修订必须明确 --id')
    if args.revision and args.repair:a.error('revision 和 repair 不能同时指定')
    local_only()
    if args.software_first:os.environ['WW_HF_SOFTWARE_FIRST']='1'
    chosen=None;guard=None
    guardianship=guardian_lock(args.slot) if args.watch and args.slot else contextlib.nullcontext()
    guardianship.__enter__()
    while guard is None:
        waiting_retire=ROOT/'production-feed'/'slots'/f'{args.slot}.retire' if args.slot else None
        if waiting_retire and waiting_retire.exists():
            waiting_retire.unlink(missing_ok=True);guardianship.__exit__(None,None,None);return
        for n in ([args.slot] if args.slot else range(1,9)):
            candidate=slot_lock(n)
            try:candidate.__enter__()
            except ValueError:continue
            guard=candidate;chosen=n;break
        if guard is None:
            log('slot_wait',pid=os.getpid())
            if not args.watch:return
            time.sleep(min(10,args.interval))
    try:
        log('slot_online',pid=os.getpid(),slot=chosen,from_position=args.from_position)
        watched=[ROOT/'local_worker.py',ROOT/'batch.py',ROOT/'compose_observation.py',ROOT/'general_observation.py',ROOT/'worker_qa.py',ROOT/'tools/offline_stills_render.cjs',batch.WECHAT.parent/'.agents/skills/wanwuhui-science-video/scripts/layout.py',batch.WECHAT.parent/'.agents/skills/wanwuhui-science-video/scripts/audio.py',batch.WECHAT.parent/'.agents/skills/wanwuhui-science-video/scripts/finish.py']
        startup=[batch.digest(p) for p in watched];restart=False
        while True:
            retire=ROOT/'production-feed'/'slots'/f'{chosen}.retire'
            if retire.exists():
                retire.unlink(missing_ok=True);log('slot_retired',pid=os.getpid(),slot=chosen);break
            result=run_cycle(args)
            retire=ROOT/'production-feed'/'slots'/f'{chosen}.retire'
            if retire.exists():
                retire.unlink(missing_ok=True);log('slot_retired',pid=os.getpid(),slot=chosen);break
            if not args.watch:break
            if [batch.digest(p) for p in watched]!=startup:
                log('rolling_restart',pid=os.getpid(),slot=chosen);restart=True;break
            if result=='busy':time.sleep(random.uniform(2,5))
            elif result in ('idle','feed_error'):time.sleep(args.interval)
    finally:
        guard.__exit__(None,None,None)
        guardianship.__exit__(None,None,None)
    if restart:
        subprocess.Popen([sys.executable,'-u','-B','-X','utf8',str(ROOT/'local_worker.py'),'--watch','--slot',str(chosen),'--interval',str(args.interval),'--from-position',str(args.from_position)],cwd=str(ROOT),stdin=subprocess.DEVNULL,stdout=sys.stdout,stderr=sys.stderr,creationflags=subprocess.CREATE_NO_WINDOW|subprocess.DETACHED_PROCESS)
if __name__=='__main__':main()
