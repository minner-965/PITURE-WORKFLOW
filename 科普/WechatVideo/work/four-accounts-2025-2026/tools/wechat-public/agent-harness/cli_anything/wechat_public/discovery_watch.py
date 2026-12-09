"""Bounded public author discovery and trusted local export inbox watcher."""
import hashlib,json,os,subprocess,sys,tempfile,time
from datetime import datetime,timezone,timedelta
from pathlib import Path
from urllib.parse import urlsplit
import click
from cli_anything.wechat_public.core import archive
from cli_anything.wechat_public import author_catalog_cli as catalog
from cli_anything.wechat_public.edition_batch_cli import collect_batch,account_lock

def read(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def write_changed(p,value):
    p=Path(p);content=(json.dumps(value,ensure_ascii=False,indent=2)+'\n').encode('utf8');p.parent.mkdir(parents=True,exist_ok=True)
    if p.exists() and p.read_bytes()==content:return False
    temp=None
    try:
        with tempfile.NamedTemporaryFile(dir=p.parent,prefix='.watch-',delete=False) as f:temp=Path(f.name);f.write(content);f.flush();os.fsync(f.fileno())
        os.replace(temp,p);return True
    finally:
        if temp:temp.unlink(missing_ok=True)
def utcnow():return datetime.now(timezone.utc)
def host_stop(batch,host):return Path(batch)/'tools/wechat-public/site-stops'/(hashlib.sha256(host.encode()).hexdigest()[:24]+'.json')
def mark_restricted(batch,host,url,error):
    p=host_stop(batch,host);p.parent.mkdir(parents=True,exist_ok=True)
    try:
        with p.open('x',encoding='utf8') as f:json.dump({'host':host,'url':url,'reason':'restricted','error':error,'observed_at':utcnow().isoformat()},f,ensure_ascii=False)
    except FileExistsError:pass

def seed(batch,account):
    batch=Path(batch);paths=([batch/'sources/xiaoma/public-index/amz123.json'] if account=='xiaoma' else [batch/'tools/wechat-public/catalog-kankan.jsonl'])
    found={}
    for p in paths:
        if not p.exists():continue
        try:
            raw=p.read_text(encoding='utf-8-sig')
            try:rows=json.loads(raw)
            except json.JSONDecodeError:rows=[json.loads(x) for x in raw.splitlines() if x.strip()]
            for a in rows:
                url=a.get('source_url') or a.get('url');title=a.get('title');day=str(a.get('source_published_at') or a.get('site_date') or '')[:10]
                if url and title and day:found[url]={'url':url,'title':title,'site_date':day,'account_key':account,'origin':'已保存公开作者目录'}
        except (OSError,ValueError,TypeError):continue
    return found

def discover(batch,account,max_pages=3,timeout=30,delay=1.3,emit=None):
    """Bounded consecutive observed pages; unmatched remain explicitly separate."""
    if account not in catalog.AUTHOR:raise ValueError('此账号没有已核实公开作者目录')
    batch=Path(batch);emit=emit or (lambda _:None);root=batch/'tools/wechat-public/watch';state_file=root/(account+'-catalog.json');progress_file=root/(account+'-status.json')
    state=read(state_file) if state_file.exists() else {'version':1,'account':account,'observations':seed(batch,account),'next_url':None}
    if state.get('account')!=account:raise ValueError('catalog state account mismatch')
    observations=state['observations'];page=state.get('next_url') or catalog.AUTHOR[account][0];host=urlsplit(page).hostname
    if host_stop(batch,host).exists():return {'account':account,'status':'restricted_site_stopped','host':host,'catalog':str(state_file)}
    last=read(progress_file) if progress_file.exists() else {};next_allowed=last.get('next_allowed')
    if next_allowed and utcnow()<datetime.fromisoformat(next_allowed):return {'account':account,'status':'backoff','next_allowed':next_allowed,'catalog':str(state_file)}
    pages=0;unchanged=0;reason='budget';errors=0
    try:
        while page and pages<max_pages:
            if host_stop(batch,host).exists():reason='restricted_site_stopped';break
            if pages:time.sleep(max(1.3,delay))
            soup=catalog.fetch_catalog(page,timeout);rows,next_url=catalog.parse_catalog(soup,page);pages+=1
            if not rows:raise catalog.SourceProblem('unconfirmed','公开作者页没有识别到文章列表')
            fresh=0
            for row in rows:
                url=row['url'];record={'url':url,'title':row['title'],'site_date':row['site_date'],'account_key':account,'origin':'公开作者目录，非微信原发'}
                if url not in observations:fresh+=1
                observations[url]=record
            unchanged=unchanged+1 if not fresh else 0
            state.update(observations=observations,next_url=next_url);write_changed(state_file,state)
            emit({'account':account,'page':page,'visible':len(rows),'new':fresh,'next':next_url})
            if unchanged>=2:state['next_url']=None;write_changed(state_file,state);reason='两页无新条目';break
            if not next_url:state['next_url']=None;write_changed(state_file,state);reason='无可见下一页';break
            page=next_url
    except catalog.SourceProblem as exc:
        errors=1;reason=exc.code
        if exc.code in ('restricted','challenge','rate_limited','429'):mark_restricted(batch,host,page,str(exc))
        state['next_url']=page;write_changed(state_file,state)
        emit({'account':account,'status':exc.code,'error':str(exc),'page':page})
    # An isolated document remains unmatched until a unique selected WeChat
    # directory title exists. No WeChat URL or time is inferred.
    queue=read(batch/'queue.json')['articles'];scope=read(batch/'collection-scope.json')['accounts'][account];through=archive.effective_through(scope).isoformat()
    import unicodedata
    def norm(s):return ''.join(unicodedata.normalize('NFKC',str(s or '')).split())
    titles={}
    for a in queue:
        if a.get('account_key')==account and a.get('in_range') is True:
            day=str(a.get('published_at') or '')[:10]
            if scope['collect_from']<=day<=through:titles.setdefault(norm(a.get('title')),[]).append(a['id'])
    matched=[];unmatched=[]
    for v in observations.values():
        day=v.get('site_date','')[:10]
        if not scope['collect_from']<=day<=through:continue
        ids=titles.get(norm(v.get('title')),[])
        entry={**v,'wechat_original':False}
        if len(ids)==1:matched.append({**entry,'catalog_id':ids[0]})
        else:unmatched.append({**entry,'status':'未匹配微信目录' if not ids else '同题归属待核'})
    matched.sort(key=lambda x:(x['site_date'],x['url']),reverse=True);unmatched.sort(key=lambda x:(x['site_date'],x['url']),reverse=True)
    candidate=root/(account+'-matched.jsonl');candidate.parent.mkdir(parents=True,exist_ok=True)
    content=''.join(json.dumps(v,ensure_ascii=False)+'\n' for v in matched)
    if not candidate.exists() or candidate.read_text(encoding='utf8')!=content:
        fd,temp=tempfile.mkstemp(dir=candidate.parent,prefix='.candidates-')
        try:
            with os.fdopen(fd,'w',encoding='utf8') as f:f.write(content);f.flush();os.fsync(f.fileno())
            os.replace(temp,candidate)
        finally:
            if os.path.exists(temp):os.unlink(temp)
    write_changed(root/(account+'-unmatched.json'),{'account':account,'wechat_original':False,'articles':unmatched})
    wait=900 if not errors else 3600;result={'account':account,'status':'restricted_site_stopped' if host_stop(batch,host).exists() else ('backoff_after_error' if errors else 'observed'),'pages':pages,'reason':reason,'matched':len(matched),'unmatched':len(unmatched),'candidate_file':str(candidate),'unmatched_file':str(root/(account+'-unmatched.json')),'next_allowed':(utcnow()+timedelta(seconds=wait)).isoformat()}
    write_changed(progress_file,result);return result

def import_inbox(batch):
    """Process at most 20 new/changed exports per account without deleting any."""
    batch=Path(batch);out=[];changed=[]
    for code in archive.ACCOUNTS:
        inbox=(batch/'official-html-inbox'/code).resolve()
        progress=batch/'tools/wechat-public/watch/inbox'/(code+'.json')
        state=read(progress) if progress.exists() else {'version':1,'account':code,'items':{}}
        if state.get('account')!=code or not isinstance(state.get('items'),dict):raise ValueError('inbox progress account mismatch')
        if state.get('needs_sync') is True:changed.append(code)
        processed=0
        for meta in sorted(inbox.glob('*.json')) if inbox.exists() else []:
            if processed>=20:break
            raw=meta.read_bytes();fingerprint=hashlib.sha256();fingerprint.update(raw)
            d=None;html_bytes=None;pre_error=None
            try:
                d=json.loads(raw.decode('utf-8-sig'))
                html=(inbox/d['html_path']).resolve()
                if not html.is_relative_to(inbox) or not html.is_file():raise ValueError('HTML 路径无效')
                st=html.stat()
                if st.st_size>12_000_000:
                    fingerprint.update(f'oversized:{st.st_size}:{st.st_mtime_ns}'.encode());raise ValueError('HTML 文件超过 12 MB')
                html_bytes=html.read_bytes();fingerprint.update(html_bytes)
            except (OSError,ValueError,TypeError,KeyError,json.JSONDecodeError) as exc:
                pre_error=str(exc);fingerprint.update(('error:'+type(exc).__name__+':'+pre_error).encode('utf8'))
            key=meta.name;digest=fingerprint.hexdigest();old=state['items'].get(key,{})
            if old.get('fingerprint')==digest:continue
            processed+=1
            try:
                if pre_error:raise ValueError(pre_error)
                if d.get('trusted_export') is not True:raise ValueError('缺少可信官方导出标记')
                result=archive.import_trusted_html(batch,code,d['url'],d['title'],html_bytes,True)
                event={'account':code,'metadata':str(meta),'status':result['status']}
                if result['status'] in ('imported','already_present'):
                    state['needs_sync']=True;changed.append(code)
            except (OSError,ValueError,TypeError,KeyError) as exc:event={'account':code,'metadata':str(meta),'status':'invalid_or_unconfirmed','error':str(exc)}
            state['items'][key]={'fingerprint':digest,**event,'checked_at':utcnow().isoformat()}
            write_changed(progress,state);out.append(event)
    return out,sorted(set(changed))

def cycle(batch,max_pages=3,timeout=30,emit=None):
    from cli_anything.wechat_public.production_feed import sync
    batch=Path(batch).resolve();emit=emit or (lambda _:None);inbox,changed=import_inbox(batch)
    env=dict(os.environ,PYTHONUTF8='1')
    for code in changed:
        subprocess.run([sys.executable,str(batch/'sync_reader.py'),code],env=env,check=True,capture_output=True)
        progress=batch/'tools/wechat-public/watch/inbox'/(code+'.json')
        state=read(progress);state['needs_sync']=False;write_changed(progress,state)
    qfile=batch/'queue.json';q=read(qfile);rule=read(batch/'collection-scope.json')['accounts']['xiaoma']
    needs_queue=bool(changed) or q.get('as_of')!=archive.effective_through(rule).isoformat()
    if qfile.is_file():
        needs_queue=needs_queue or any(p.stat().st_mtime_ns>qfile.stat().st_mtime_ns for p in (batch/'sources').glob('*/articles.json'))
    if needs_queue:subprocess.run([sys.executable,str(batch/'queue.py'),'status'],env=env,check=True,capture_output=True)
    observed=[]
    for code in ('xiaoma','kankan'):
        try:
            result=discover(batch,code,max_pages=max_pages,timeout=timeout,emit=emit);observed.append(result)
            if result['status']=='observed' and result['matched']:
                time.sleep(1.3)
                try:
                    capture=collect_batch(batch,code,Path(result['candidate_file']),delay=1.3,timeout=timeout,emit=emit,retry_network=True)
                    result['capture_status']=capture['status']
                except (OSError,ValueError,KeyError) as exc:result['capture_status']='error';result['capture_error']=str(exc)
        except (OSError,ValueError,KeyError) as exc:observed.append({'account':code,'status':'error','error':str(exc)})
        if observed and observed[-1].get('account')==code and (observed[-1].get('status')=='error' or observed[-1].get('capture_status')=='error'):
            write_changed(batch/'tools/wechat-public/watch'/(code+'-status.json'),{**observed[-1],'recorded_at':utcnow().isoformat()})
    result={'inbox':inbox,'accounts':observed+[{'account':code,'status':'local_official_export_inbox; no verified public subscription','inbox':str(batch/'official-html-inbox'/code)} for code in ('analysis','baixiaomiao')],'feed':sync(batch)}
    index=subprocess.run([sys.executable,str(batch/'refresh_article_index.py')],env=env,check=True,capture_output=True,text=True,encoding='utf8')
    result['article_index']=json.loads(index.stdout.strip().splitlines()[-1])
    emit({'status':'cycle_complete',**result});return result

def watch_loop(batch,continuous,interval,pages,timeout,emit=print,sleep=time.sleep):
    """Record failures and retry boundedly only in explicitly continuous mode."""
    batch=Path(batch).resolve();status_file=batch/'tools/wechat-public/watch/service-status.json'
    state=read(status_file) if status_file.exists() else {'version':1,'consecutive_errors':0,'last_error':None}
    while True:
        try:
            result=cycle(batch,pages,timeout,emit)
        except (OSError,ValueError,KeyError,subprocess.SubprocessError) as exc:
            count=int(state.get('consecutive_errors',0))+1;delay=min(900,30*(2**min(count-1,5)))
            state.update(status='backoff',consecutive_errors=count,last_error={'type':type(exc).__name__,'message':str(exc),'at':utcnow().isoformat()},next_retry=(utcnow()+timedelta(seconds=delay)).isoformat())
            try:write_changed(status_file,state)
            except OSError as status_error:emit({'status':'status_write_failed','error':str(status_error)})
            emit({'status':'cycle_error','error':str(exc),'retry_in_seconds':delay if continuous else None})
            if not continuous:raise
            sleep(delay);continue
        state.update(status='running' if continuous else 'complete',consecutive_errors=0,last_success=utcnow().isoformat(),next_retry=None)
        try:write_changed(status_file,state)
        except OSError as status_error:emit({'status':'status_write_failed','error':str(status_error)})
        if not continuous:return result
        sleep(interval)

@click.command('watch')
@click.option('--continuous',is_flag=True,help='Keep checking in this process; default runs one bounded cycle.')
@click.option('--interval',default=1800,type=click.IntRange(min=900),show_default=True)
@click.option('--pages',default=3,type=click.IntRange(1,10),show_default=True)
@click.option('--timeout',default=30.0,type=click.FloatRange(1,120),show_default=True)
@click.pass_context
def watch(ctx,continuous,interval,pages,timeout):
    """Poll official local-export inboxes and verified public author pages."""
    batch=Path(ctx.obj['batch']).resolve();lock=batch/'tools/wechat-public/watch/watch.lock'
    try:
        with account_lock(lock):
            watch_loop(batch,continuous,interval,pages,timeout,lambda x:click.echo(json.dumps(x,ensure_ascii=False)))
    except (OSError,ValueError,KeyError,subprocess.SubprocessError) as exc:raise click.ClickException(str(exc)) from exc
