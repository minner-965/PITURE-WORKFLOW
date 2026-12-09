"""Bounded resumable collection of independent author-column editions.

The only network operation is the existing capture_edition backend. Previously
restricted exact URLs are never retried; a new restriction stops the whole run.
"""
from collections import Counter
from contextlib import contextmanager
from datetime import datetime,timezone
from hashlib import sha256
import json,os,re,time,unicodedata
from pathlib import Path
from urllib.parse import urlsplit,urlunsplit
import click
from cli_anything.wechat_public.core.archive import ACCOUNTS, effective_through
from cli_anything.wechat_public import public_sources_cli as upstream

def key_title(value):return ''.join(unicodedata.normalize('NFKC',str(value or '')).split())
def key_url(value):
    try:
        p=urlsplit(str(value or '').strip());return urlunsplit((p.scheme.lower(),p.netloc.lower(),p.path.rstrip('/'),p.query,'')) if p.scheme and p.netloc else ''
    except ValueError:return ''
def read(path):return json.loads(Path(path).read_text(encoding='utf-8-sig'))
def save(path,data):
    path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_suffix(path.suffix+'.'+str(os.getpid())+'.tmp')
    try:
        with tmp.open('w',encoding='utf8') as f:json.dump(data,f,ensure_ascii=False,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if tmp.exists():tmp.unlink()
def load_input(path):
    text=Path(path).read_text(encoding='utf-8-sig');
    try:values=json.loads(text)
    except json.JSONDecodeError:values=[json.loads(x) for x in text.splitlines() if x.strip()]
    if not isinstance(values,list) or any(not isinstance(x,dict) for x in values):raise ValueError('输入必须是 JSON 对象数组或 JSONL')
    return values

def previous_urls(batch,account):
    base=Path(batch)/'sources'/account/'public-index';found=set()
    # Existing captures, not author-page indexes or leads.
    for f in [base/'amz123-column/archive.json',base/'amz520-column/archive.json',base/'column-archive.json']:
        if not f.is_file():continue
        for x in read(f):
            if isinstance(x,dict):
                u=key_url(x.get('source_url') or x.get('url'))
                if u:found.add(u)
    for f in (base/'cli-editions').glob('*.json'):
        d=read(f);u=key_url(d.get('source_url'))
        if u:found.add(u)
    return found

def verified_receipts(batch,account):
    """Only an identity-matched local receipt with intact body proves recovery."""
    base=(Path(batch)/'sources'/account/'public-index'/'cli-editions').resolve();out={}
    for f in base.glob('*.json'):
        try:
            d=read(f);url=key_url(d.get('source_url'));relative=d.get('text_path') or ''
            body=(base/relative).resolve()
            if (d.get('account_key')!=account or d.get('wechat_original') is not False or not url
                or not relative or not body.is_relative_to(base/'texts') or not body.is_file() or not body.stat().st_size):continue
            if sha256(body.read_bytes()).hexdigest()!=d.get('body_sha256'):continue
            out[url]={'receipt':str(f),'title':d.get('title',''),'body_sha256':d['body_sha256']}
        except (OSError,ValueError,TypeError,KeyError):continue
    legacy=base.parent
    for f in (legacy/'amz123-column/archive.json',legacy/'amz520-column/archive.json',legacy/'column-archive.json'):
        if not f.is_file():continue
        for d in read(f):
            try:
                if not isinstance(d,dict) or d.get('wechat_source') is not False or not d.get('verification'):continue
                if key_title(d.get('account') or d.get('author'))!=key_title(upstream.IDENTITIES[account][0]):continue
                url=key_url(d.get('source_url'));relative=d.get('text_path') or '';body=(legacy/relative).resolve()
                if not url or not relative or not body.is_relative_to(legacy) or not body.is_file() or not body.stat().st_size:continue
                out.setdefault(url,{'receipt':str(f),'title':d.get('title',''),'body_sha256':sha256(body.read_bytes()).hexdigest(),'proof_kind':'legacy_record_computed_hash'})
            except (OSError,ValueError,TypeError,KeyError):continue
    return out

def retryable_network(result):
    if result.get('status') not in ('network_error','timeout','read_timeout'):return False
    msg=str(result.get('error') or '')
    return not re.search(r'429|403|401|challenge|captcha|verif|restrict|验证|验证码|付费|paywall|rate.limit|频繁|限流',msg,re.I)

def migrate_attempts(result):
    if result.get('status') in ('network_error','timeout','read_timeout') and 'attempts' not in result:
        result['attempts']=1
        result.setdefault('attempt_history',[{'attempt':1,'status':result.get('status'),'error':result.get('error',''),'recorded':'legacy'}])
    return result

def stopped_urls(batch,account):
    base=Path(batch)/'sources'/account/'public-index';found=set()
    if not base.exists():return found
    for f in base.rglob('stop.json'):
        data=read(f); records=data if isinstance(data,list) else [data]
        for x in records:
            if isinstance(x,dict) and re.search(r'restrict|challenge|429|验证|风控|限制|频繁',str(x.get('reason',''))+' '+str(x.get('status','')),re.I):
                u=key_url(x.get('url') or x.get('source_url'))
                if u:found.add(u)
    return found

@contextmanager
def account_lock(path):
    import msvcrt
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('a+b') as f:
        f.seek(0,2)
        if f.tell()==0:f.write(b'0');f.flush()
        f.seek(0)
        try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        except OSError as e:raise ValueError('此账号已有批量采集运行') from e
        try:yield
        finally:f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)

def collect_batch(batch,account,input_file,delay=1.3,timeout=20,emit=None,retry_network=False):
    batch=Path(batch).resolve();input_file=Path(input_file).resolve()
    if account not in ACCOUNTS:raise ValueError('未知账号')
    if delay<1.3:raise ValueError('间隔不可小于 1.3 秒')
    entries=load_input(input_file);config=read(batch/'collection-scope.json')['accounts'][account]
    queue=read(batch/'queue.json')['articles']; allowed={}
    for x in queue:
        if x.get('account_key')!=account or x.get('in_range') is not True:continue
        day=str(x.get('published_at') or '')[:10]
        if day>='2026-01-01' and config['collect_from']<=day<=effective_through(config).isoformat():
            allowed.setdefault(key_title(x.get('title')),[]).append(x)
    out=batch/'sources'/account/'public-index'/'cli-editions'/'progress';runkey=sha256(str(input_file).encode('utf8')).hexdigest()[:12];state_path=out/(account+'-'+runkey+'.json')
    say=emit or (lambda x:None)
    with account_lock(out/(account+'.lock')):
        state=read(state_path) if state_path.exists() else {'version':1,'account':account,'input':str(input_file),'results':{},'status':'new'}
        if state.get('account')!=account or state.get('input')!=str(input_file):raise ValueError('进度文件与输入不匹配')
        for old_result in state['results'].values():migrate_attempts(old_result)
        state.update(status='running',updated_at=datetime.now(timezone.utc).isoformat());save(state_path,state)
        existing=previous_urls(batch,account); recovered=verified_receipts(batch,account); blocked=stopped_urls(batch,account);seen={};last_request=None
        conflicts={}
        for entry in entries:
            k=key_url(entry.get('source_url') or entry.get('url')); t=key_title(entry.get('title'))
            if k and t:conflicts.setdefault(k,set()).add(t)
        stop_dir=batch/'tools'/'wechat-public'/'site-stops'
        try:
            for row_index,row in enumerate(entries):
                raw=str(row.get('source_url') or row.get('url') or '').strip();url=key_url(raw);title=str(row.get('title') or '').strip();site=str(row.get('source_published_at') or row.get('site_date') or '')[:10]
                if not url or not title:
                    missing='input-row:'+str(row_index)
                    if missing not in state['results']:
                        result={'status':'invalid_input','row':row_index,'url':raw,'title':title};state['results'][missing]=result;save(state_path,state);say(result)
                    continue
                if len(conflicts.get(url,()))>1:
                    if url not in state['results']:
                        result={'status':'duplicate_title_conflict','url':raw,'title':title};state['results'][url]=result;save(state_path,state);say(result)
                    continue
                if url in seen:continue
                seen[url]=key_title(title)
                previous=state['results'].get(url);retrying=False
                if previous and previous.get('status') in ('network_error','timeout','read_timeout','request_in_progress'):
                    proof=recovered.get(url)
                    if proof and key_title(proof['title'])==key_title(title):
                        result={**previous,'status':'recovered_from_receipt',**proof};state['results'][url]=result;save(state_path,state);say(result);continue
                    if not retryable_network(previous) or not retry_network or int(previous.get('attempts',1))>=3:continue
                    retrying=True
                elif previous and previous.get('status') not in ('not_unique_2026_match','site_date_outside_or_unknown','input_account_mismatch','duplicate_title_conflict'):continue
                found=allowed.get(key_title(title),[])
                host=urlsplit(raw).hostname or ''; stop_file=stop_dir/(sha256(host.encode()).hexdigest()[:24]+'.json')
                if row.get('account') and key_title(row['account'])!=key_title(upstream.IDENTITIES[account][0]):result={'status':'input_account_mismatch','url':raw,'title':title}
                elif len(found)!=1:result={'status':'not_unique_2026_match','url':raw,'title':title}
                elif not re.fullmatch(r'\d{4}-\d{2}-\d{2}',site) or not site>='2026-01-01' or not config['collect_from']<=site<=effective_through(config).isoformat():result={'status':'site_date_outside_or_unknown','url':raw,'title':title}
                elif url in blocked:result={'status':'previously_restricted','url':raw,'title':title}
                elif url in existing and not retrying:result={'status':'already_archived','url':raw,'title':title}
                elif stop_file.exists():
                    state['status']='stopped_restriction';state['stopped_url']=raw;state['stopped_host']=host;save(state_path,state);say({'status':'previously_stopped_site','url':raw,'host':host,'progress':str(state_path)});return state
                else:
                    try:
                        if last_request is not None:
                            remaining=delay-(time.monotonic()-last_request)
                            if remaining>0:time.sleep(remaining)
                        last_request=time.monotonic()
                        attempts=int(previous.get('attempts',1))+1 if retrying else 1
                        history=list(previous.get('attempt_history',[])) if retrying else []
                        state['results'][url]={'status':'request_in_progress','url':raw,'title':title,'attempts':attempts,'attempt_history':history};save(state_path,state)
                        result=upstream.capture_edition(batch,account,raw,timeout,expected_title=title)
                    except upstream.SourceProblem as exc:
                        result={'status':exc.code,'url':raw,'title':title,'error':str(exc)}
                    event={'attempt':attempts,'status':result.get('status','unknown'),'recorded':datetime.now(timezone.utc).isoformat()}
                    if result.get('error'):event['error']=result['error']
                    history.append(event);result.update(attempts=attempts,attempt_history=history)
                state['results'][url]=result;state['updated_at']=datetime.now(timezone.utc).isoformat();save(state_path,state);say(result)
                if result.get('status') in ('restricted','challenge','rate_limited','429'):
                    stop_dir.mkdir(parents=True,exist_ok=True)
                    try:
                        with stop_file.open('x',encoding='utf8') as marker:json.dump({'host':host,'url':raw,'reason':result.get('status'),'observed_at':datetime.now(timezone.utc).isoformat()},marker,ensure_ascii=False)
                    except FileExistsError:pass
                    state['status']='stopped_restriction';state['stopped_url']=raw;state['stopped_host']=host;save(state_path,state);say({'status':'stopped_restriction','url':raw,'progress':str(state_path)});return state
            status_values={x.get('status') for x in state['results'].values()}
            state['status']='needs_review' if 'request_in_progress' in status_values else 'complete_with_restrictions' if status_values.intersection({'restricted','challenge','rate_limited','429'}) else 'complete'
            save(state_path,state)
        except BaseException:
            state['status']='interrupted';save(state_path,state);raise
    summary=dict(Counter(x.get('status','unknown') for x in state['results'].values()));say({'status':state['status'],'progress':str(state_path),'counts':summary});return state

@click.command('collect')
@click.option('--account',required=True,type=click.Choice(ACCOUNTS))
@click.option('--input','input_file',required=True,type=click.Path(exists=True,dir_okay=False,path_type=Path))
@click.option('--delay',default=1.3,type=click.FloatRange(min=1.3),show_default=True)
@click.option('--timeout',default=20.0,type=click.FloatRange(1,60),show_default=True)
@click.option('--retry-network',is_flag=True,help='Retry ordinary network errors only, at most three attempts total.')
@click.pass_context
def collect(ctx,account,input_file,delay,timeout,retry_network):
    """Resume selected 2026 same-title independent editions with rate limiting."""
    try:
        def emit(row):click.echo(json.dumps(row,ensure_ascii=False),nl=True)
        collect_batch(ctx.obj['batch'],account,input_file,delay,timeout,emit,retry_network=retry_network)
    except (OSError,ValueError,KeyError,json.JSONDecodeError) as exc:raise click.ClickException(str(exc)) from exc
