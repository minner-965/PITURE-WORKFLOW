"""Read native-reader exports only; no client database or authenticated APIs."""
import hashlib,json,re,os,tempfile
from pathlib import Path
from urllib.parse import urlsplit,parse_qs,urlencode
DEFAULT_BATCH=Path(r'F:\codex\WechatVideo\work\four-accounts-2025-2026')
IDENTITIES={'xiaoma':('小马看跨境电商','MzkwNTY1NzQ3MA=='),'kankan':('侃侃跨境那些事儿','MzY0MDEzMDgyNQ=='),'analysis':('进口跨境分析','MzkzOTYzNDE5Ng=='),'baixiaomiao':('跨境进口百晓喵','Mzk0NjcwODQ4NQ==')}
# The batch workspace owns the shared scope policy; load it by absolute path
# so the editable harness and the bundled production Python use identical logic.
import importlib.util
_scope_spec=importlib.util.spec_from_file_location('four_account_scope_policy',DEFAULT_BATCH/'scope_policy.py')
_scope_module=importlib.util.module_from_spec(_scope_spec);_scope_spec.loader.exec_module(_scope_module)
effective_through=_scope_module.effective_through

ACCOUNTS=tuple(IDENTITIES)
class ArchiveError(ValueError):pass

def read(path):
    try:return json.loads(Path(path).read_text(encoding='utf-8-sig'))
    except (OSError,ValueError) as e:raise ArchiveError(f'cannot read archive metadata: {e}') from e

def show(batch,account,source_id):
    batch=Path(batch).resolve()
    if account not in ACCOUNTS:raise ArchiveError('unknown account')
    if not re.fullmatch(r'\d+-\d+',source_id):raise ArchiveError('invalid source_id')
    item_path=batch/'reader'/account/'items'/(source_id+'.json'); item=read(item_path)
    if item.get('source_id',source_id)!=source_id:raise ArchiveError('source_id mismatch')
    if item.get('account')!=IDENTITIES[account][0]:raise ArchiveError('account name mismatch')
    url=item.get('url','');u=urlsplit(url);q=parse_qs(u.query)
    if u.scheme!='https' or u.hostname!='mp.weixin.qq.com' or not all(q.get(k) for k in ('__biz','mid','idx','sn')) or q['__biz'][0]!=IDENTITIES[account][1] or f"{q['mid'][0]}-{q['idx'][0]}"!=source_id:raise ArchiveError('official article URL/source_id mismatch')
    body_path=item.get('body_path') or ''
    base=(batch/'sources'/account).resolve(); target=(base/body_path).resolve()
    if not body_path or not target.is_relative_to(base/'texts') or not target.is_file():raise ArchiveError('body missing or outside account texts')
    content=target.read_bytes(); actual=hashlib.sha256(content).hexdigest()
    if not content:raise ArchiveError('empty body')
    expected=None; snap=batch/'preserved-2025-bodies.json'
    if snap.exists():
        matches=[x for x in read(snap).get('articles',[]) if x.get('account_key')==account and x.get('url')==url]
        if len(matches)>1:raise ArchiveError('ambiguous preserved identity')
        if matches:expected=matches[0].get('body_sha256')
    if expected and actual!=expected:raise ArchiveError('preserved body SHA-256 mismatch')
    return {'mode':'local_read_only','network_used':False,'account_key':account,'account':item.get('account'),'source_id':source_id,'title':item.get('title'),'published_at_original':item.get('published_at'),'url':url,'body_path':str(target),'body_sha256':actual,'expected_sha256':expected,'integrity':'verified_against_snapshot' if expected else 'computed_no_prior_digest','body_bytes':len(content),'item_path':str(item_path)}

def status(batch):
    batch=Path(batch).resolve();report={}
    for account in ACCOUNTS:
        directory=batch/'reader'/account/'items';ok=bad=0
        for f in directory.glob('*.json') if directory.is_dir() else []:
            try:show(batch,account,f.stem);ok+=1
            except ArchiveError:bad+=1
        report[account]={'verified':ok,'unavailable_or_invalid':bad}
    queue=batch/'queue.json'
    if queue.exists():
        for row in read(queue).get('articles',[]):
            bucket=report.get(row.get('account_key'))
            if bucket is not None:
                counts=bucket.setdefault('scope_status',{})
                key=row.get('scope_status','未分类');counts[key]=counts.get(key,0)+1
    return {'mode':'local_read_only','network_used':False,'batch':str(batch),'accounts':report}

def _strong_url(url):
    """Return canonical identity and normalized official long link, if complete."""
    try:
        p=urlsplit(url);q=parse_qs(p.query,keep_blank_values=True)
        if p.scheme!='https' or p.hostname!='mp.weixin.qq.com' or p.username or p.password or p.port not in (None,443):
            raise ArchiveError('invalid official URL')
        fields=('__biz','mid','idx','sn')
        if p.path!='/s' or not all(len(q.get(k,[]))==1 and q[k][0] for k in fields):return None,None
        identity={k:q[k][0] for k in fields}
        if not identity['mid'].isdigit() or not identity['idx'].isdigit():raise ArchiveError('invalid article identity')
        return identity,'https://mp.weixin.qq.com/s?'+urlencode([(k,identity[k]) for k in fields])
    except ValueError as e:raise ArchiveError('invalid official URL') from e

def _publish_new(path,content):
    """Publish complete fsynced bytes without overwriting; return created flag."""
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(mode='wb',dir=path.parent,prefix='.wechat-',suffix='.tmp',delete=False) as f:
            tmp=Path(f.name);f.write(content);f.flush();os.fsync(f.fileno())
        try:os.link(tmp,path);return True
        except FileExistsError:return False
    finally:
        if tmp is not None:tmp.unlink(missing_ok=True)

def _same_identity_url(left,right):
    a,_=_strong_url(left);b,_=_strong_url(right)
    return a is not None and a==b

def import_trusted_html(batch,account,url,expected_title,html_text,apply=False):
    """Validate a trusted local export and optionally create new archive files."""
    from cli_anything.wechat_public.core.public_web import parse_article,PublicWebError
    try:data=parse_article(html_text,url)
    except PublicWebError as e:raise ArchiveError(f'{e.code}: {e}') from e
    raw=html_text.encode('utf8') if isinstance(html_text,str) else html_text
    return import_public_data(batch,account,url,expected_title,data,apply,
                              provenance='用户提供的可信微信官方 HTML 导出',
                              source_html_sha256=hashlib.sha256(raw).hexdigest())

def import_public_data(batch,account,url,expected_title,data,apply=False,*,provenance='微信官方公开网页实时获取',source_html_sha256=None):
    """Validate a freshly fetched article and optionally create new archive files."""
    from datetime import datetime,timezone,timedelta
    from zoneinfo import ZoneInfo
    batch=Path(batch).resolve()
    if account not in IDENTITIES:raise ArchiveError('unknown account')
    if data.get('status')!='body_available':raise ArchiveError('article body not available')
    supplied, _ = _strong_url(url)
    parsed=urlsplit(url)
    if supplied is None:
        # Only an ordinary official short link can be resolved by HTML canonical.
        if not re.fullmatch(r'/s/[A-Za-z0-9_-]+',parsed.path) or any(k in parse_qs(parsed.query) for k in ('__biz','mid','idx','sn')):
            raise ArchiveError('input URL lacks a strong identity')
    canonical, canonical_url = _strong_url(data.get('url') or '')
    if canonical is None:raise ArchiveError('official HTML canonical identity incomplete')
    if supplied is not None and supplied!=canonical:raise ArchiveError('official HTML canonical identity mismatch')
    fields=data.get('source_id') or {}
    if any(fields.get(k) and fields[k]!=canonical[k] for k in ('__biz','mid','idx','sn')):raise ArchiveError('official HTML canonical identity mismatch')
    if canonical['__biz']!=IDENTITIES[account][1]:raise ArchiveError('official account identifier mismatch')
    url=canonical_url
    source_id=canonical['mid']+'-'+canonical['idx']
    if data.get('author')!=IDENTITIES[account][0]:raise ArchiveError('official author missing or mismatched')
    if not expected_title.strip() or data.get('title','').strip()!=expected_title.strip():raise ArchiveError('official title missing or mismatched')
    body=data.get('text','').strip()
    if len(body)<70:raise ArchiveError('article body too short for reliable import')
    try:
        published=datetime.fromisoformat(data.get('published_at','').replace('Z','+00:00'))
        if published.tzinfo is None:raise ValueError('missing timezone')
        bj=published.astimezone(timezone(timedelta(hours=8)))
    except ValueError as e:raise ArchiveError('publication instant is not independently verified') from e
    config=read(batch/'collection-scope.json')['accounts'][account]
    if not config['collect_from']<=bj.date().isoformat()<=effective_through(config).isoformat():raise ArchiveError('outside account collection scope')
    target=batch/'sources'/account/'texts'/(source_id+'.txt'); item=batch/'reader'/account/'items'/(source_id+'.json')
    content=(body+'\n').encode('utf8'); digest=hashlib.sha256(content).hexdigest()
    def same_existing_item():
        previous=show(batch,account,source_id)
        existing=read(item)
        if previous['body_sha256']!=digest or previous['title']!=expected_title or not _same_identity_url(previous['url'],url):
            raise ArchiveError('existing item conflicts; original preserved')
        try:
            old_time=datetime.fromisoformat(str(existing.get('official_published_at') or existing['published_at']).replace('Z','+00:00'))
            if old_time.tzinfo is None or old_time.astimezone(timezone.utc)!=published.astimezone(timezone.utc):raise ValueError()
        except (KeyError,ValueError,TypeError) as e:raise ArchiveError('existing publication time conflicts; original preserved') from e
        return {'status':'already_present','mode':'local_only','source_id':source_id,'body_sha256':digest,'written':False}
    if item.exists():return same_existing_item()
    if target.exists() and target.read_bytes()!=content:raise ArchiveError('body path already exists with different content; original preserved')
    record={'account':IDENTITIES[account][0],'title':expected_title,'published_at':bj.isoformat(),'published_at_original':published.astimezone(ZoneInfo('America/New_York')).isoformat(),'published_at_origin':'官方时间戳换算的纽约时间（非客户端读屏）','official_published_at':published.isoformat(),'url':url,'body_path':'texts/'+source_id+'.txt','source_id':source_id,'source':provenance,'source_html_sha256':source_html_sha256,'body_sha256':digest}
    if apply:
        # Each published file is complete; a crash between them is recoverable
        # when the orphan body matches this strong article identity and bytes.
        created_body=_publish_new(target,content)
        if not created_body and target.read_bytes()!=content:raise ArchiveError('concurrent body conflicts; original preserved')
        item_bytes=(json.dumps(record,ensure_ascii=False,indent=2)+'\n').encode('utf8')
        if not _publish_new(item,item_bytes):return same_existing_item()
    return {'status':'imported' if apply else 'validated_dry_run','mode':'local_only','source_id':source_id,'published_at':bj.isoformat(),'body_sha256':digest,'item_path':str(item),'body_path':str(target),'written':apply}
