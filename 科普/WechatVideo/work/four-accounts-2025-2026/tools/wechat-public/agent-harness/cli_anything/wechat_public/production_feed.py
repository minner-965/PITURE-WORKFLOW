"""Build an offline source feed: verified WeChat originals or signed author editions.

No GUI, network, queue updates, archive updates or video production. A source
edition is never presented as a WeChat original or as evidence of its time.
"""
import argparse,hashlib,json,os,re,sys,tempfile,time,unicodedata
from collections import Counter
from datetime import date,datetime,timezone,timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
from urllib.parse import parse_qs,urlsplit
from cli_anything.wechat_public.core.archive import DEFAULT_BATCH,IDENTITIES,effective_through
from cli_anything.wechat_public.public_sources_cli import validate_url,SourceProblem

def read(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def norm(s):return ''.join(unicodedata.normalize('NFKC',str(s or '')).split())
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def safe_text(root,path):
    p=Path(path).resolve(); base=Path(root).resolve()
    return p if p.is_relative_to(base) and p.is_file() and p.stat().st_size else None

def official_url(url,code):
    try:
        p=urlsplit(url or '');q=parse_qs(p.query)
        return (p.scheme=='https' and p.hostname=='mp.weixin.qq.com' and not p.username and not p.password and p.path=='/s'
            and all(len(q.get(k,[]))==1 and q[k][0] for k in ('__biz','mid','idx','sn'))
            and q['__biz'][0]==IDENTITIES[code][1] and q['mid'][0].isdigit() and q['idx'][0].isdigit())
    except (ValueError,KeyError):return False

def activity(batch):
    states={}
    for root in ('episodes','batch-projects','staging'):
        for d in sorted((batch/root).glob('*')):
            if not d.is_dir():continue
            try:
                plan=read(d/'plan.json') if (d/'plan.json').is_file() else {}
                aid=plan.get('articleId') or (d.name if root in ('episodes','batch-projects') and (d/'article.json').is_file() else None)
                if not aid:continue
                stage='in_progress'
                if (d/'成片.mp4').is_file():
                    proof=read(d/'验收.json')
                    if proof.get('filmSHA256')==sha(d/'成片.mp4'):stage='film_generated'
                if states.get(aid,{}).get('state')!='film_generated':states[aid]={'state':stage,'project':str(d)}
            except (OSError,ValueError,TypeError):continue
    return states

def build(batch,as_of=None):
    batch=Path(batch).resolve();queue=read(batch/'queue.json');scope=read(batch/'collection-scope.json')
    as_of=effective_through(scope['accounts']['xiaoma'],as_of)
    frozen_file=batch/scope.get('preserved_2025_snapshot','preserved-2025-bodies.json')
    frozen={x['id']:x for x in read(frozen_file).get('articles',[])} if frozen_file.exists() else {}
    rows=queue.get('articles');
    if not isinstance(rows,list):raise ValueError('queue.json missing articles')
    byid={};warnings=[];selected=[]
    for a in rows:
        if not isinstance(a,dict):continue
        code=a.get('account_key');aid=a.get('id');rule=scope.get('accounts',{}).get(code)
        if code not in IDENTITIES or not aid or not rule or a.get('identity_ambiguous'):continue
        day=str(a.get('published_at') or '')[:10]
        snap=frozen.get(aid);is_old=bool(a.get('preserved_2025') and snap and snap.get('account_key')==code and snap.get('url')==a.get('url')) and day.startswith('2025') and code in ('xiaoma','kankan')
        if day>as_of.isoformat() or not (is_old or (rule['collect_from']<=day<=as_of.isoformat())):continue
        # A New York date-only card on the current last day can cross midnight
        # into tomorrow in Beijing and remains pending until its instant is known.
        if not is_old and a.get('date_precision')!='time' and day==as_of.isoformat():continue
        if aid in byid:raise ValueError('duplicate article ID: '+aid)
        byid[aid]=a
    versions={};receipt_count=0
    for code in IDENTITIES:
        base=batch/'sources'/code/'public-index'/'cli-editions'
        for f in sorted(base.glob('*.json')):
            try:
                d=read(f);aid=d.get('catalog_id');a=byid.get(aid)
                if not a or a.get('account_key')!=code or d.get('account_key')!=code or d.get('account')!=IDENTITIES[code][0] or d.get('wechat_original') is not False:continue
                if not norm(a.get('title')) or norm(a['title'])!=norm(d.get('title')):continue
                site_date=str(d.get('site_date') or '');day=site_date[:10];rule=scope['accounts'][code]
                if not re.fullmatch(r'\d{4}-\d{2}-\d{2}',day) or not rule['collect_from']<=day<=as_of.isoformat():continue
                if code in ('xiaoma','kankan') and not (day>='2026-01-01' and str(a.get('published_at') or '')[:10]>='2026-01-01'):continue
                source_url=d.get('source_url','');host=validate_url(source_url)
                author=urlsplit(d.get('author_url',''))
                if author.scheme!='https' or author.hostname!=host or author.username or author.password:continue
                rel=d.get('text_path') or '';p=safe_text(base/'texts',base/rel)
                if not p or sha(p)!=d.get('body_sha256') or len(p.read_text(encoding='utf-8-sig').strip())<100:continue
                edition={'kind':'author_edition','path':str(p),'sha256':d['body_sha256'],'source_url':source_url,'site_date':site_date,'author_url':d['author_url'],'provenance':'独立署名作者专栏版；非微信原文','receipt':str(f),'integrity':'收据记录哈希已核对'}
                versions.setdefault(aid,[]).append(edition);receipt_count+=1
            except (OSError,ValueError,TypeError,KeyError,UnicodeError,SourceProblem) as exc:warnings.append({'path':str(f),'reason':str(exc)})
    # Legacy independent author editions have no stable queue ID in their
    # receipts. Link only when account and normalized title uniquely identify
    # one eligible queue item, and the original archive explicitly documented
    # author verification; file path and content are checked locally.
    bytitle={}
    for aid,a in byid.items():bytitle.setdefault((a['account_key'],norm(a.get('title'))),[]).append(aid)
    legacy_paths={'xiaoma':['amz123-column/archive.json','amz520-column/archive.json'],'kankan':['column-archive.json']}
    for code,files in legacy_paths.items():
        base=batch/'sources'/code/'public-index'
        for filename in files:
            file=base/filename
            if not file.exists():continue
            try:records=read(file)
            except (OSError,ValueError,TypeError) as exc:warnings.append({'path':str(file),'reason':str(exc)});continue
            for d in records:
                try:
                    if not isinstance(d,dict) or d.get('wechat_source') is not False or not d.get('verification'):continue
                    if norm(d.get('account') or d.get('author'))!=norm(IDENTITIES[code][0]):continue
                    candidates=bytitle.get((code,norm(d.get('title'))),[])
                    if len(candidates)!=1:continue
                    aid=candidates[0];a=byid[aid];site_date=str(d.get('source_published_at') or '');day=site_date[:10]
                    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}',day) or not scope['accounts'][code]['collect_from']<=day<=as_of.isoformat():continue
                    if not (day>='2026-01-01' and str(a.get('published_at') or '')[:10]>='2026-01-01'):continue
                    source_url=d.get('source_url','');validate_url(source_url)
                    rel=d.get('text_path') or '';p=safe_text(base,base/rel)
                    if not p or len(p.read_text(encoding='utf-8-sig').strip())<100:continue
                    edition={'kind':'author_edition','path':str(p),'sha256':sha(p),'source_url':source_url,'site_date':site_date,'author_url':None,'provenance':'历史登记的署名作者专栏版；非微信原文','receipt':str(file),'integrity':'本次计算哈希，历史登记未记录摘要'}
                    versions.setdefault(aid,[]).append(edition);receipt_count+=1
                except (OSError,ValueError,TypeError,KeyError,UnicodeError,SourceProblem) as exc:warnings.append({'path':str(file),'reason':str(exc)})
    states=activity(batch)
    for aid,a in byid.items():
        code=a['account_key'];editions=sorted(versions.get(aid,[]),key=lambda x:(x.get('integrity')!='收据记录哈希已核对',x['site_date'],x['source_url']))
        unique=[];seen=set()
        for x in editions:
            marker=x['source_url']
            if marker not in seen:seen.add(marker);unique.append(x)
        wx=None;path=a.get('body_path');source=batch/'sources'/code/'texts'
        try:
            p=safe_text(source,path) if path else None
            if p and official_url(a.get('url'),code):
                digest=sha(p);frozen_hash=(frozen.get(aid) or {}).get('body_sha256') if a.get('preserved_2025') else None
                if frozen_hash and digest!=frozen_hash:warnings.append({'article_id':aid,'reason':'preserved WeChat body hash mismatch'})
                else:wx={'kind':'wechat','path':str(p),'sha256':digest,'source_url':a['url'],'provenance':'已保存的微信原文','site_date':None}
        except (OSError,ValueError,TypeError) as exc:warnings.append({'article_id':aid,'reason':str(exc)})
        sources=([wx] if wx else [])+unique
        if not sources:continue
        selected.append({'article_id':aid,'account_key':code,'account':a.get('account'),'title':a.get('title'),'catalog_published_at':a.get('published_at'),'date_precision':a.get('date_precision'),'published_at_origin':a.get('published_at_origin'),'scope_status':'保留已存2025正文' if a.get('preserved_2025') else '新范围内','selected':sources[0],'alternatives':sources[1:],'production':states.get(aid,{'state':'not_started','project':None})})
    counter=Counter(x['selected']['kind'] for x in selected);unstarted=Counter(x['selected']['kind'] for x in selected if x['production']['state']=='not_started')
    return {'version':1,'generated_at':datetime.now(timezone.utc).isoformat(),'timezone':'Asia/Shanghai','as_of':as_of.isoformat(),'as_of_calendar':'America/New_York','queue_path':str(batch/'queue.json'),'articles':selected,'counts':{'unique_article_ids':len(selected),'selected_by_kind':dict(counter),'not_started_by_kind':dict(unstarted),'verified_edition_receipts':receipt_count,'warnings':len(warnings)},'warnings':warnings}

def sync(batch,as_of=None):
    import msvcrt
    batch=Path(batch).resolve();dest=batch/'production-feed'/'sources.json';dest.parent.mkdir(parents=True,exist_ok=True)
    with (dest.parent/'sync.lock').open('a+b') as lock:
        lock.seek(0,2)
        if lock.tell()==0:lock.write(b'0');lock.flush()
        lock.seek(0)
        for attempt in range(300):
            try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1);break
            except OSError as e:
                if attempt==299:raise ValueError('source feed refresh lock timed out') from e
                time.sleep(.1)
        tmp=None
        try:
            data=build(batch,as_of)
            if dest.exists():
                try:
                    previous=read(dest)
                    if {k:v for k,v in previous.items() if k!='generated_at'}=={k:v for k,v in data.items() if k!='generated_at'}:
                        return {'path':str(dest),'status':'unchanged','counts':data['counts']}
                except (OSError,ValueError,TypeError):pass
            with tempfile.NamedTemporaryFile('w',encoding='utf8',dir=dest.parent,prefix='.sources-',suffix='.tmp',delete=False) as f:
                tmp=Path(f.name);json.dump(data,f,ensure_ascii=False,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
            for attempt in range(100):
                try:os.replace(tmp,dest);break
                except PermissionError:
                    if attempt==99:raise
                    time.sleep(.02)
            return {'path':str(dest),'status':'updated','counts':data['counts']}
        finally:
            if tmp:tmp.unlink(missing_ok=True)
            lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)

import click
@click.group('feed')
def feed_cli():
    """Prepare local-only production source feed."""
@feed_cli.command('status')
@click.option('--as-of',default=None,help='User-local calendar date YYYY-MM-DD.')
@click.pass_context
def feed_status(ctx,as_of):
    try:click.echo(json.dumps({'mode':'read_only','network_used':False,'counts':build(ctx.obj['batch'],as_of)['counts']},ensure_ascii=False))
    except (OSError,ValueError,TypeError,KeyError) as e:raise click.ClickException(str(e)) from e
@feed_cli.command('sync')
@click.option('--as-of',default=None,help='User-local calendar date YYYY-MM-DD.')
@click.pass_context
def feed_sync(ctx,as_of):
    try:click.echo(json.dumps(sync(ctx.obj['batch'],as_of),ensure_ascii=False))
    except (OSError,ValueError,TypeError,KeyError) as e:raise click.ClickException(str(e)) from e

from cli_anything.wechat_public.discovery_watch import watch
feed_cli.add_command(watch)

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('action',choices=['status','sync']);parser.add_argument('--batch',type=Path,default=DEFAULT_BATCH);parser.add_argument('--as-of',type=date.fromisoformat,default=None,help='User-local calendar date (YYYY-MM-DD); default: America/New_York today');args=parser.parse_args()
    try:
        result=sync(args.batch,args.as_of) if args.action=='sync' else {'mode':'read_only','network_used':False,'counts':build(args.batch,args.as_of)['counts']}
        print(json.dumps(result,ensure_ascii=False))
    except (OSError,ValueError,TypeError,KeyError,json.JSONDecodeError) as exc:print('source feed: '+str(exc),file=sys.stderr);raise SystemExit(1)
if __name__=='__main__':main()
