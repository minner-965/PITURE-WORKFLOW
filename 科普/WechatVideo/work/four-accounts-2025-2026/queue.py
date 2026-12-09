"""Conservative four-account queue; never advances the legacy two-account batch."""
import argparse, hashlib, json, os, re, shutil, sqlite3, subprocess, sys, tempfile, time
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import urlsplit, parse_qs, urlencode
from scope_policy import effective_through

ROOT = Path(__file__).resolve().parent
ACCOUNTS = ('xiaoma','kankan','analysis','baixiaomiao')
TZ = timezone(timedelta(hours=8))
SCOPE_FILE = ROOT/'collection-scope.json'
ENTRY = Path('F:/codex/矩阵制片/02-公众号科普.cmd')

def read(p):
    return json.loads(p.read_text(encoding='utf-8-sig'))
def write(p, data):
    p.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile('w',encoding='utf8',dir=p.parent,prefix='.queue-',suffix='.tmp',delete=False) as f:
        json.dump(data,f,ensure_ascii=False,indent=2);f.write('\n');tmp=Path(f.name)
    try:
        for attempt in range(100):
            try:os.replace(tmp,p);break
            except PermissionError:
                if attempt==99:raise
                time.sleep(.02)
    finally:tmp.unlink(missing_ok=True)
def urlkey(url):
    p=urlsplit((url or '').strip())
    q=parse_qs(p.query)
    if p.hostname not in ('mp.weixin.qq.com',) or not all(q.get(k) for k in ('__biz','mid','idx','sn')):
        return None
    return 'https://mp.weixin.qq.com/s?'+urlencode([(k,q[k][0]) for k in ('__biz','mid','idx','sn')])
def instant(value):
    if isinstance(value,(float,int)):
        return datetime.fromtimestamp(value / 1000 if value > 1e11 else value,timezone.utc).astimezone(TZ)
    if not isinstance(value,str) or not value.strip():
        raise ValueError('发布时间未知')
    d=datetime.fromisoformat(value.strip().replace('Z','+00:00'))
    return d.replace(tzinfo=TZ) if d.tzinfo is None else d.astimezone(TZ)
def bodypath(v, source):
    if not v: return None
    p=Path(v)
    if p.is_absolute(): return p
    for base in (source, ROOT):
        candidate=base/p
        if candidate.is_file(): return candidate.resolve()
    return (source/p).resolve()
def coverage(code, target):
    # Evidence remains read-only; each account has its own new-collection start.
    source=ROOT/'sources'/code
    try:
        ev=read(source/'evidence.json'); config=read(SCOPE_FILE)['accounts'][code]
        start=datetime.fromisoformat(config['collect_from']).date()
        oldest=instant(ev['oldest_visible']).date(); newest=instant(ev['newest_visible']).date()
        paths=ev.get('evidence_files',[])
        files=[Path(x) if Path(x).is_absolute() else source/Path(x) for x in paths]
        complete=ev.get('continuous') is True and (oldest < start or ev.get('no_older_articles') is True)
        return bool(complete and files and all(x.is_file() for x in files) and newest >= target.date())
    except (ValueError,KeyError,TypeError,OSError):return False


def collect(as_of=None):
    rows=[]; issues=[]; seen={}; ids={}
    scope=read(SCOPE_FILE); saved=read(ROOT/scope['preserved_2025_snapshot'])
    preserved={x['id']:x for x in saved['articles']}
    # Check and persist each account's continuous coverage once per refresh.
    # Later rows compare against its already-verified upper date, without I/O.
    coverage_through={}
    for code in ACCOUNTS:
        if not coverage(code,datetime.min.replace(tzinfo=TZ)):coverage_through[code]=None;continue
        try:coverage_through[code]=instant(read(ROOT/'sources'/code/'evidence.json')['newest_visible']).date()
        except (OSError,ValueError,KeyError,TypeError):coverage_through[code]=None
    for code in ACCOUNTS:
        source=ROOT/'sources'/code; path=source/'articles.json'
        if not path.is_file():
            issues.append(f'{code}: 未提供目录'); continue
        try:
            data=read(path)
            if not isinstance(data,list): raise ValueError('必须是数组')
        except (OSError,ValueError) as e:
            issues.append(f'{code}: {e}'); continue
        for i,a in enumerate(data):
            if not isinstance(a,dict):
                issues.append(f'{code}[{i}]: 条目不是对象'); continue
            rawdate=a.get('published_at'); dt=None
            try:
                if rawdate: dt=instant(rawdate)
            except (ValueError,TypeError,OverflowError,OSError):
                issues.append(f'{code}[{i}]: 日期无法识别')
            # Unknown dates remain in the registry, outside-range dates are retained but excluded from production.
            key=urlkey(a.get('url'))
            title=str(a.get('title') or '').strip()
            identity=code+'\0'+title
            ident='four-'+hashlib.sha256(identity.encode()).hexdigest()[:20]
            if not title: ident='four-'+hashlib.sha256((code+'\0'+str(a.get('url') or i)).encode()).hexdigest()[:20]
            item=dict(id=ident, account=a.get('account') or code, account_key=code, title=title,
                      published_at=(dt.isoformat() if dt and (isinstance(rawdate,(int,float)) or (isinstance(rawdate,str) and re.search(r'\d{1,2}:\d{2}',rawdate))) else str(rawdate) if dt else None),
                      published_at_original=a.get('published_at_original') or rawdate, published_at_origin=a.get('published_at_origin') or ('客户端纽约日期，时分待核' if dt and not (isinstance(rawdate,(int,float)) or re.search(r'\d{1,2}:\d{2}',str(rawdate))) else '来源时间'),
                      date_precision=('time' if isinstance(rawdate,(int,float)) or (isinstance(rawdate,str) and re.search(r'\d{1,2}:\d{2}',rawdate)) else 'date' if dt else 'unknown'),
                      url=key or (a.get('url') or ''), original_url=a.get('url') or '',
                      body_path=str(bodypath(a.get('body_path'),source) or ''),
                      order=a.get('order',a.get('idx')), source_index=i,
                      in_range=None)
            if key and key in seen:
                old=seen[key]
                if old['published_at'] != item['published_at'] or old['title'] != title: issues.append(f'{code}[{i}]: 重复链接元数据冲突')
                elif not old['body_path'] and item['body_path']: old['body_path']=item['body_path']
                continue
            ids.setdefault(ident,[]).append(item)
            if key: seen[key]=item
            rows.append(item)
    # Directory slots distinguish same titles by date and, on the same date, the
    # recorded visible order. URL enrichment must not change the assigned slot ID.
    for base, group in ids.items():
        if len(group)<2: continue
        def slot_order(x):
            try: return int(x['order'])
            except (TypeError,ValueError): return None
        # Preserve the long-standing title ID for the earliest recorded list slot.
        group.sort(key=lambda x:(slot_order(x) is None,slot_order(x) if slot_order(x) is not None else x['source_index'],x['source_index']))
        slots=[]
        for x in group:
            day=str(x.get('published_at_original') or x.get('published_at') or '')[:10]
            order=slot_order(x)
            slot=(day,order)
            slots.append(slot)
        for index,x in enumerate(group):
            day,order=slots[index]
            same_day=sum(1 for d,_ in slots if d==day)
            # Missing dates, or same-day entries without distinct actual order, remain local ambiguities.
            ambiguous=not day or (same_day>1 and (order is None or slots.count((day,order))>1))
            if index:
                signature=day+'|'+(str(order) if order is not None else 'unknown')
                x['id']=base+'-'+hashlib.sha256(signature.encode()).hexdigest()[:10]
            if ambiguous:x['identity_ambiguous']=True
        if len({x['id'] for x in group})!=len(group):
            for x in group:x['identity_ambiguous']=True
    # Snapshot identities are keyed by official article URL, not a mutable
    # title/list position; later same-title insertions cannot displace them.
    saved_by_url={urlkey(x.get('url')):x for x in saved['articles'] if urlkey(x.get('url'))}
    pinned=set()
    for x in rows:
        old=saved_by_url.get(urlkey(x.get('url')))
        if old and old['account_key']==x['account_key']:
            x['id']=old['id']; pinned.add(old['id'])
    for x in rows:
        old=saved_by_url.get(urlkey(x.get('url')))
        if x['id'] in pinned and not (old and old['id']==x['id'] and old['account_key']==x['account_key']):
            signature=x['account_key']+'|'+str(x.get('url') or '')+'|'+str(x.get('published_at_original') or '')+'|'+str(x.get('order'))
            x['id']='-'.join(x['id'].split('-')[:2])+'-'+hashlib.sha256(signature.encode()).hexdigest()[:10]
    # Compare only actual Beijing instants; a date-only New York boundary can
    # fall on either side of the Beijing date and is explicitly unresolved.
    for x in rows:
        rule=scope['accounts'][x['account_key']]; old=preserved.get(x['id'])
        dt=instant(x['published_at']) if x.get('published_at') else None
        start=datetime.fromisoformat(rule['collect_from']).date()
        through=effective_through(rule,as_of)
        original=str(x.get('published_at_original') or x.get('published_at') or '')[:10]
        boundary=False
        if dt and x['date_precision']=='date':
            d=datetime.fromisoformat(original).date()
            boundary=(d+timedelta(days=1)==start or d==through)
        if boundary:
            x['in_range']=None; x['scope_status']='北京时间边界待核'
        elif old and dt and dt.date()<=through:
            # Preserve only the exact previously saved WeChat identity.
            if old.get('url') and urlkey(old['url'])!=urlkey(x.get('url')):
                x['in_range']=None; x['scope_status']='保留身份冲突待核'
                issues.append(x['account_key']+': 保留身份原文链接冲突 '+x['id'])
            else:
                x['in_range']=True; x['scope_status']='保留已存2025正文'; x['preserved_2025']=True
                x['preserved_body_sha256']=old.get('body_sha256')
        elif dt and start <= dt.date() <= through:
            x['in_range']=True; x['scope_status']='新范围内'
        elif dt:
            x['in_range']=False; x['scope_status']='历史目录保留，范围外'
        else:
            x['in_range']=None; x['scope_status']='日期待核'
    def ordernum(item):
        try: return int(item['order'])
        except (ValueError,TypeError):
            q=parse_qs(urlsplit(item['url']).query)
            try: return int(q['idx'][0])
            except (KeyError,ValueError,TypeError): return item['source_index']
    # Sort by day first; exact times are comparable only if all same-day entries have times.
    byday={}
    for x in rows:
        if x['published_at']: byday.setdefault(str(x['published_at'])[:10],[]).append(x)
    def sortkey(x):
        if not x['published_at']: return ('9999',0,0,0,x['source_index'])
        day=str(x['published_at'])[:10]; same=byday[day]
        alltime=all(a['date_precision']=='time' for a in same)
        return (day, x['published_at'] if alltime else '', ACCOUNTS.index(x['account_key']), ordernum(x), x['source_index'])
    rows.sort(key=sortkey)
    for item in rows:
        p=Path(item['body_path']) if item['body_path'] else None
        item['body_available']=bool(p and p.is_file() and p.stat().st_size)
        if item['body_available'] and item.get('preserved_body_sha256') and hashlib.sha256(p.read_bytes()).hexdigest()!=item['preserved_body_sha256']:
            item['body_available']=False; item['scope_status']='保留正文哈希变化待核'
            issues.append(item['account_key']+': 保留正文哈希变化 '+item['id'])
        item['coverage_confirmed']=bool(item['published_at'] and all(coverage_through[c] is not None and coverage_through[c]>=instant(item['published_at']).date() for c in ACCOUNTS))
        item['episode_dir']=str(ROOT/'episodes'/item['id'])
        day=byday.get(str(item.get('published_at') or '')[:10],[])
        item['order_basis']='时间' if len(day)<2 or all(x['date_precision']=='time' for x in day) else '同日按截图账号顺序及号内可见顺序/idx，跨号先后未证实'
    return rows,issues

def delivered(item):
    ep=Path(item['episode_dir'])
    try:
        proof=read(ep/'验收.json'); plan=read(ep/'plan.json')
        if plan['articleId']!=item['id'] or plan['account']!=item['account']: return False
        for name,field in [('plan.json','planSHA256'),('成片.srt','srtSHA256'),('口播稿.md','scriptSHA256'),('成片.mp4','filmSHA256')]:
            if hashlib.sha256((ep/name).read_bytes()).hexdigest()!=proof[field]: return False
        db=sqlite3.connect('file:F:/codex/矩阵制片/交付记录.sqlite3?mode=ro',uri=True)
        try: row=db.execute('SELECT sha FROM films WHERE channel=? AND id=?',('article','单篇/'+item['account']+'/'+item['id'])).fetchone()
        finally: db.close()
        review=read(ep/'成片人工验收.json')
        return bool(row and row[0]==proof['filmSHA256'] and review.get('filmSHA256')==proof['filmSHA256']
                    and all(review.get(k) is True for k in ('opening','captions','ending','audio','visual_variety'))
                    and str(review.get('notes','')).strip())
    except (OSError,KeyError,ValueError,TypeError,sqlite3.Error): return False

def status(as_of=None):
    rows,issues=collect(as_of)
    for x in rows: x['delivered']=delivered(x)
    pending=next((x for x in rows if x['in_range'] is True and not x['delivered']),None)
    report={'range':'按账号分范围；北京时间','as_of':effective_through(read(SCOPE_FILE)['accounts']['xiaoma'],as_of).isoformat(),'scope_file':'collection-scope.json','articles':rows,'issues':issues,'next':pending}
    write(ROOT/'queue.json',report)
    print(json.dumps({'count':len(rows),'issues':issues,'next':pending},ensure_ascii=False,indent=2))
    return rows,issues,pending

def unresolved_may_precede(candidate, rows):
    """Block only uncertainty capable of changing this candidate's order."""
    target=candidate.get('published_at')
    if not target:return True
    target_day=instant(target).date()
    for x in rows:
        if x.get('in_range') is not None:continue
        value=x.get('published_at_original') or x.get('published_at')
        if not value:return True
        try:
            # New York date-only can map to the same or next Beijing day;
            # a known instant has its exact Beijing day. Either may affect a
            # same-day sort, so same-day uncertainty remains conservative.
            earliest=(datetime.fromisoformat(str(value)[:10]).date()
                      if x.get('date_precision')=='date' else instant(x['published_at']).date())
        except (ValueError,TypeError,KeyError,OverflowError):return True
        if earliest <= target_day:return True
    return False

def main():
    p=argparse.ArgumentParser(); p.add_argument('action',choices=['status','prepare','render','handoff']); p.add_argument('--as-of',default=None,help='用户本地日期 YYYY-MM-DD'); args=p.parse_args()
    rows,issues,item=status(args.as_of)
    if args.action=='status': return
    if not item: raise ValueError('没有待制作文章')
    ep=Path(item['episode_dir']); ep.mkdir(parents=True,exist_ok=True)
    record=ep/'article.json'
    if record.exists() and read(record)['id']!=item['id']: raise ValueError('工程身份冲突')
    if not record.exists(): write(record,item)
    if args.action=='prepare':
        print(f'工程已准备：{ep}。请依据真实完整原文创作 plan.json，记录来源及镜头，审查近期成片；之后运行 render。')
        return
    if issues or unresolved_may_precede(item,rows) or not item['coverage_confirmed'] or not item['body_available'] or item.get('identity_ambiguous'):
        raise ValueError('目录存在待核问题、覆盖未确认或正文缺失；可先准备工程，正式交付前须核实')
    if args.action=='handoff':
        matches=[]
        for staged in (ROOT/'staging').glob('*/plan.json'):
            try:
                if read(staged).get('articleId')==item['id']: matches.append(staged.parent)
            except (OSError,ValueError): continue
        if len(matches)!=1: raise ValueError('未找到唯一匹配的暂存工程')
        staged=matches[0]
        proof=read(staged/'验收.json')
        try:
            visual=read(staged/'成片人工验收.json')
        except OSError: raise ValueError('暂存片尚未完成人工试听与成片验收')
        if visual.get('filmSHA256')!=proof['filmSHA256'] or not all(visual.get(k) is True for k in ('opening','captions','ending','audio','visual_variety')) or not str(visual.get('notes','')).strip():
            raise ValueError('暂存片人工验收未完成或与当前成片不匹配')
        existing=[p for p in ep.iterdir() if p.name!='article.json']
        if existing:
            try:
                if read(ep/'验收.json')['filmSHA256']!=proof['filmSHA256'] or hashlib.sha256((ep/'成片.mp4').read_bytes()).hexdigest()!=proof['filmSHA256']:
                    raise ValueError('目标工程已有不同内容')
            except (OSError,KeyError): raise ValueError('目标工程已有未完成内容，保留现场并人工核对')
        for name,field in [('plan.json','planSHA256'),('成片.srt','srtSHA256'),('口播稿.md','scriptSHA256'),('成片.mp4','filmSHA256')]:
            if hashlib.sha256((staged/name).read_bytes()).hexdigest()!=proof[field]: raise ValueError('暂存文件与验收不符: '+name)
        if not existing: shutil.copytree(staged,ep,dirs_exist_ok=True)
    plan=read(ep/'plan.json')
    if any(plan.get(k)!=item[v] for k,v in [('articleId','id'),('account','account'),('title','title')]): raise ValueError('计划与队列文章不匹配')
    if not str(plan.get('source','')).strip() or (item['url'] and urlkey(item['url']) and urlkey(plan.get('source',''))!=item['url']): raise ValueError('计划来源缺失或不匹配')
    if not (ep/'人工复核.json').exists(): raise ValueError('缺少人工复核.json：须核对事实、画面、素材出处及跨集差异')
    review=read(ep/'人工复核.json')
    fields=('facts','sources','within_episode_variation','between_episode_variation','no_urls_or_qr')
    if not all(review.get(k) is True for k in fields) or not str(review.get('notes','')).strip(): raise ValueError('人工复核未完成或缺具体说明')
    if args.action=='handoff':
        subprocess.run([str(Path('F:/codex/WechatVideo/_kit/runtime/python/python.exe')),'-B','-X','utf8',str(Path('F:/codex/矩阵制片/delivery.py')),'single',str(ep)],check=True)
    else:
        subprocess.run(['cmd','/c',str(ENTRY),str(ep)],check=True)
    print('渲染与交付入口已运行。请逐项人工审片并填写成片人工验收.json，再运行 status 确认推进。')
if __name__=='__main__':
    try: main()
    except (ValueError,OSError,KeyError,subprocess.CalledProcessError) as e:
        print('未推进：'+str(e),file=sys.stderr); sys.exit(1)
