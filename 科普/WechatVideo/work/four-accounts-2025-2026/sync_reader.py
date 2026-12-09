"""Import saved WeChat reader snapshots. Never drives the UI or legacy queues."""
import json, os, re, sys, tempfile, time, unicodedata
from pathlib import Path
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

NY=ZoneInfo("America/New_York")

def client_time(x):
    """Reader naive minutes are displayed by the New York client; offsets stay authoritative."""
    raw=x.get("published_at")
    if not isinstance(raw,str) or not re.search(r"\d{1,2}:\d{2}",raw): return x
    if x.get("published_at_original"): return x
    d=datetime.fromisoformat(raw.replace("Z","+00:00"))
    if d.tzinfo is None:
        d=d.replace(tzinfo=NY)
        origin="America/New_York client display"
    else: origin="explicit offset"
    return {**x,"published_at_original":raw,"published_at_origin":origin,"published_at":d.astimezone(timezone(timedelta(hours=8))).isoformat()}
from urllib.parse import urlsplit, parse_qs

ROOT=Path(__file__).resolve().parent
ACCOUNTS={'xiaoma':'小马看跨境电商','kankan':'侃侃跨境那些事儿','analysis':'进口跨境分析','baixiaomiao':'跨境进口百晓喵'}

def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))
def write(path, obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile('w',encoding='utf8',dir=path.parent,prefix='.sync-',suffix='.tmp',delete=False) as f:
        json.dump(obj,f,ensure_ascii=False,indent=2);f.write('\n');tmp=Path(f.name)
    try:
        for attempt in range(100):
            try:os.replace(tmp,path);break
            except PermissionError:
                if attempt==99:raise
                time.sleep(.02)
    finally:tmp.unlink(missing_ok=True)
def titlekey(value):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC",str(value or ""))).strip()

def day(value):
    try: return date.fromisoformat(str(value)[:10])
    except (ValueError,TypeError): return None
def wxurl(value):
    try:
        p=urlsplit(value or '')
        if p.scheme!='https' or p.hostname!='mp.weixin.qq.com': return False
        if re.fullmatch(r'/s/[\w-]+',p.path): return True
        return p.path=='/s' and all(parse_qs(p.query).get(x) for x in ('__biz','mid','idx','sn'))
    except ValueError: return False

def infer(label, anchor, prev):
    s=str(label or '').strip(); base=prev or anchor
    if not s: return None, 'empty date label'
    rel={'今天':0,'昨天':1,'前天':2}
    if s in rel:
        d=anchor-timedelta(days=rel[s]); return (d,None) if d<=base else (None,'relative date contradicts descending order')
    w=re.fullmatch(r'(?:星期|周)([一二三四五六日天])',s)
    if w:
        n='一二三四五六日'.index('日' if w[1]=='天' else w[1]); d=anchor-timedelta(days=(anchor.weekday()-n)%7)
        if d>base: return None,'weekday contradicts descending order'
        return d,None
    m=re.fullmatch(r'(?:(\d{4})年)?(\d{1,2})月(\d{1,2})日?',s)
    if not m:
        d=day(s); return (d,None) if d else (None,'unrecognised date label')
    y=int(m[1]) if m[1] else base.year; month=int(m[2]); dd=int(m[3])
    try: d=date(y,month,dd)
    except ValueError: return None,'invalid date'
    if not m[1] and d>base:
        if base.month<=2 and month>=11:
            try: d=date(y-1,month,dd)
            except ValueError: return None,'invalid date'
        else: return None,'non-monotonic month/day; year not inferred'
    if d>base: return None,'explicit date contradicts descending order'
    return d,None

def sync(code):
    account=ACCOUNTS[code]; source=ROOT/'sources'/code; reader=ROOT/'reader'/code; source.mkdir(parents=True,exist_ok=True)
    oldfile=source/'articles.json'; old=read(oldfile) if oldfile.exists() else []
    if not isinstance(old,list): raise ValueError(f'{oldfile}: expected array')
    leads=[x for x in old if isinstance(x,dict) and (x.get('source_url') and not wxurl(x.get('url')))]
    if leads:
        lp=source/'leads.json'; prior=read(lp) if lp.exists() else []
        seen={x.get('source_url') for x in prior if isinstance(x,dict)}
        prior.extend(x for x in leads if x.get('source_url') not in seen); write(lp,prior)
    listfile=reader/'list.json'; lst=read(listfile) if listfile.exists() else None
    if lst is not None and (not isinstance(lst,dict) or lst.get('account')!=account): raise ValueError(f'{listfile}: account mismatch')
    rows=[]; warnings=[]; anchor=day(lst.get('as_of')) if lst else None
    if lst and not anchor: raise ValueError(f'{listfile}: as_of must be ISO date')
    if lst:
        prev=anchor
        for pos,x in enumerate(lst.get('items',[])):
            if not isinstance(x,dict) or not str(x.get('title','')).strip(): warnings.append(f'list item {pos}: invalid'); continue
            explicit=day(x.get('published_date')) if x.get('published_date') else None
            d,err=(explicit,None) if explicit else infer(x.get('date_label'),anchor,prev)
            if x.get('published_date') and not explicit: d,err=None,'invalid published_date'
            if d and d>prev: d,err=None,'date contradicts descending order'
            if d: prev=d
            if err: warnings.append(f'list item {pos}: {err}')
            rows.append({'account':account,'title':x['title'].strip(),'published_at':d.isoformat() if d else None,'url':None,'body_path':None,'order':x.get('order',pos),'date_label':x.get('date_label'),'status':'目录已见，原文待核','date_issue':err, **{k:x[k] for k in ('signature','original_id','publication_id') if x.get(k)}})
    coverage_warnings=list(warnings)  # Only the native list can affect continuity evidence.
    # A verified complete snapshot supersedes matching old catalogue-only rows.
    # Unmatched rows, identifiable distinct publications, and bodies remain available.
    terminal=('已无更多消息','没有更多了','no_more','end_of_history','已读到微信列表末端，没有更多文章')
    list_dates_now=[day(r.get('published_at')) for r in rows if day(r.get('published_at'))]
    reason=lst.get('end_reason') if lst else None
    full=bool(lst and lst.get('complete') is True and lst.get('continuous') is True and list_dates_now and not warnings and
              (reason in terminal or (reason=='连续列表已读到2025年以前' and min(list_dates_now)<date(2025,1,1))))
    old_catalog=[x for x in old if isinstance(x,dict) and not wxurl(x.get('url')) and not x.get('source_url') and x.get('account')==account]
    def superseded(x,r):
        if x.get('body_path') or x.get('published_at') != r.get('published_at'): return False
        for field in ('signature','original_id','publication_id'):
            if x.get(field) and x.get(field)!=r.get(field): return False
        a=titlekey(x.get('title')).rstrip('…·. ').strip()
        b=titlekey(r.get('title')).rstrip('…·. ').strip()
        return bool(a and b and (a==b or (min(len(a),len(b))>=8 and (a.startswith(b) or b.startswith(a)))))
    used=set()
    for x in old_catalog:
        if full and any(superseded(x,r) for r in rows): continue
        match=next((i for i,r in enumerate(rows) if i not in used and r['title']==x.get('title') and r.get('published_at')==x.get('published_at') and r.get('order')==x.get('order') and superseded(x,r)),None)
        if match is None: rows.append(x)
        else: used.add(match)
    # Only ingest reader items with matching account and a genuine public article URL.
    items=[]
    for p in sorted((reader/'items').glob('*.json')):
        x=read(p)
        if not isinstance(x,dict) or x.get('account')!=account or not x.get('title') or not wxurl(x.get('url')):
            warnings.append(f'{p.name}: account/title/WeChat URL invalid'); continue
        if x.get('published_at') and not day(x['published_at']): warnings.append(f'{p.name}: invalid published_at'); continue
        b=x.get('body_path')
        if b:
            path=(source/b).resolve()
            if not path.is_relative_to((source/'texts').resolve()) or not path.is_file(): warnings.append(f'{p.name}: missing or invalid body_path'); b=None
        items.append({**x,'body_path':b,'status':'原文已核' if b else '原文已见，正文待补'})
    # Keep previously verified articles if snapshots change or are incremental.
    items += [x for x in old if isinstance(x,dict) and wxurl(x.get('url')) and x.get('account')==account]
    unique=[]
    for x in items:
        dup=next((a for a in unique if a['url']==x['url']),None)
        if dup:
            if titlekey(dup['title'])!=titlekey(x['title']) or (dup.get('published_at') and x.get('published_at') and str(dup.get('published_at_original') or dup['published_at'])[:10]!=str(x.get('published_at_original') or x['published_at'])[:10]): warnings.append('conflicting metadata for '+x['url'])
            if not dup.get('body_path') and x.get('body_path'): dup['body_path']=x['body_path']
            continue
        unique.append(x)
    for x in unique:
        matches=[r for r in rows if titlekey(r['title'])==titlekey(x['title']) and (not r['published_at'] or not x.get('published_at') or r['published_at']==str(x.get('published_at_original') or x['published_at'])[:10])]
        competitors=[i for i in unique if titlekey(i['title'])==titlekey(x['title']) and (not i.get('published_at') or not x.get('published_at') or str(i.get('published_at_original') or i['published_at'])[:10]==str(x.get('published_at_original') or x['published_at'])[:10])]
        if len(matches)==1 and len(competitors)==1:
            row=matches[0]; directory_title=row['title']; reader_title=x['title']; row.update({k:v for k,v in x.items() if v is not None and k!='title'}); row['title']=directory_title; row['reader_title']=reader_title; row['status']='目录与原文已匹配' if x.get('body_path') else '目录与原文已匹配，正文待补'
        else:
            if matches:
                for candidate in matches: candidate['match_issue']='同名同日原文归属未确认；原文保留在 reader'
                warnings.append('ambiguous title: '+x['title']+'；原文保留于 reader，未创建额外目录槽')
                continue
            rows.append(x)
    rows=[client_time(x) if x.get('url') else x for x in rows]
    list_dates=[day(x.get('published_at_original') or x.get('published_at')) for x in rows if x.get('date_label') and day(x.get('published_at'))]
    # Out-of-range dates remain in the saved native list as boundary evidence. Unknown dates remain for review.
    # Retain future and New York boundary evidence; queue scope determines eligibility.
    rows=[x for x in rows if not day(x.get('published_at')) or date(2024,12,31)<=day(x.get('published_at'))]
    write(oldfile,rows)
    if lst:
        dates=list_dates
        end_reason=lst.get('end_reason')
        no_older=end_reason in terminal
        reached_boundary=end_reason=='连续列表已读到2025年以前' and bool(dates) and min(dates)<date(2025,1,1)
        covered=lst.get('complete') is True and lst.get('continuous') is True and bool(dates) and (no_older or reached_boundary) and not coverage_warnings
        evidence={'oldest_visible':min(dates).isoformat() if dates else None,'newest_visible':anchor.isoformat() if covered else (max(dates).isoformat() if dates else None),'latest_article_visible':max(dates).isoformat() if dates else None,'continuous':bool(covered),'evidence_files':[str(listfile.resolve())],'no_older_articles':no_older and bool(covered), 'as_of':lst['as_of'],'end_reason':lst.get('end_reason'),'declared_earliest':lst.get('earliest'),'warnings':coverage_warnings,'article_warnings':warnings[len(coverage_warnings):]}
        write(source/'evidence.json',evidence)
    return {'account':code,'entries':len(rows),'reader_items':len(unique),'warnings':warnings}

if __name__=='__main__':
    args=sys.argv[1:] or list(ACCOUNTS)
    if any(a not in ACCOUNTS for a in args): raise SystemExit('Usage: python sync_reader.py [xiaoma kankan analysis baixiaomiao]')
    for a in args: print(json.dumps(sync(a),ensure_ascii=False))
