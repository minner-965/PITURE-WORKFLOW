from datetime import datetime,timedelta
from pathlib import Path
from collections import defaultdict
import json
import os
import re
import tempfile
import sys
from html import escape
from urllib.parse import quote

folder=Path(__file__).resolve().parent
archive=folder.parent
release=archive.parents[1]/'outputs'/'公众号系列'/'2025-2026'
scope=archive/'2025-2026'
sys.path.insert(0,str(scope))
from material import RETIRED,article_material,is_readable,produced
from voice_profile import accepted,archived_delivery
import brand_editor
def read(path):
    return json.loads(path.read_text('utf-8-sig'))
def date_label(text,reference):
    m=re.fullmatch(r'(?:(\d{4})年)?(\d{1,2})月(\d{1,2})日',text)
    if m:
        year,month,day=m.groups()
        year=int(year) if year else reference.year
        return f'{year:04d}-{int(month):02d}-{int(day):02d}'
    relative={'今天':0,'昨天':1,'前天':2}
    if text in relative:
        return (reference-timedelta(days=relative[text])).date().isoformat()
    weekday=re.fullmatch(r'(?:星期|周)([一二三四五六日天])',text)
    if weekday:
        word=weekday[1].replace('天','日')
        delta=(reference.weekday()-'一二三四五六日'.index(word))%7
        return (reference-timedelta(days=delta)).date().isoformat()
    return None

verified={}
for f in (archive/'正文').glob('*.json'):
    obj=read(f)
    mat=re.search(r'(\d{4}年\d{1,2}月\d{1,2}日)\s+(\d{1,2}:\d{2})',obj['text'])
    if not mat:
        continue
    date=date_label(mat[1],datetime.fromtimestamp(f.stat().st_mtime))
    material=article_material(obj)
    hour,minute=mat[2].split(':')
    clock=f'{int(hour):02d}:{minute}'
    verified[(obj['account'],date,obj['title'])]=(obj['url'],clock,f.name,material)

retirement_file=scope/'迭代清理断点.json'
retired={(item['公众号'],item['原文']):item['断点'] for item in read(retirement_file)['已退役文章']} if retirement_file.is_file() else {}
rendered={}
for spec in scope.glob('*/delivery.json'):
    proof=spec.parent/'verified.json'
    if not proof.exists():
        continue
    job=read(spec); check=read(proof); file=Path(job['file'])
    archived=archived_delivery(spec.parent)
    if archived and accepted(job['source'],check):
        rendered[(file.parent.name,job['source'])]=(archived,check.get('edition'))
    elif accepted(job['source'],check) and (check.get('edition',{}).get('selection')=='科普逐篇创作-v1' or brand_editor.current(spec.parent,check)) and file.is_file() and file.with_suffix('.srt').is_file() and file.name==check['video'] and file.stat().st_size==check['size']:
        rendered[(file.parent.name,job['source'])]=(file,check.get('edition'))

batches={}
for name in ['检验检疫与跨境电商','跨境白皮书']:
    source=archive/(name+'-历史页.json')
    if name=='跨境白皮书' and not source.exists():
        source=scope/(name+'-在屏目录.json')
    if not source.exists():
        continue
    reference=datetime.fromtimestamp(source.stat().st_mtime)
    entries=read(source)
    grouped=defaultdict(list)
    passed_start=False
    for row in entries:
        date=date_label(row['date'],reference)
        if date is None:
            raise ValueError('Unrecognized publication date: '+row['date'])
        if date<'2025-01-01':
            passed_start=True
            continue
        if date>'2026-12-31':
            continue
        grouped[date].append(row['title'])
    result=[]
    for date in sorted(grouped):
        titles=grouped[date]
        if all((name,date,title) in verified for title in titles):
            titles=sorted(titles,key=lambda title: verified[(name,date,title)][1])
        for title in titles:
            position=len(result)+1
            row={'序号':position,'日期':date,'标题':title,'状态':'已核对目录'}
            details=verified.get((name,date,title))
            if details:
                url,time,source_file,material=details
                paid=material['preview']
                ready=is_readable(material['text']) and not paid
                row.update({'时间':time,'原文':url,'归档':source_file,'状态':'付费跳过' if paid else ('已核对原文' if ready else '待核转发或图文')})
                if paid:
                    row['跳过原因']='原发布页或转发原文付费'
                if ready:
                    row.update({'内容原文':material['url'],'内容作者':material['publisher']})
                output=rendered.get((name,url))
                if (name,url) in retired:
                    row.update(retired[name,url],状态=RETIRED)
                elif output and not paid:
                    file,edition=output
                    row.update({'状态':'已出片','成片':file.name})
                    if edition:
                        row.update({'成片风格':edition['name'],'累计成片序号':edition['seriesNumber']})
                        if edition.get('form'):row['叙事类型']=edition['form']
            result.append(row)
    batches[name]={'期间':'2025-01-01 至 2026-12-31','抓取日期':reference.date().isoformat(),'已读到2025年以前的目录':passed_start,'记录数':len(result),'最早':min(grouped),'最近':max(grouped),'同日顺序':'正文时间齐全时按发表时间，其余按公众号列表显示顺序。','文章':result}
def atomic_text(target,content):
    target.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile('w',dir=target.parent,encoding='utf8',delete=False,suffix='.part') as f:
        f.write(content)
        f.flush()
        temporary=f.name
    os.replace(temporary,target)
atomic_text(scope/'公众号制作队列.json',json.dumps(batches,ensure_ascii=False,indent=2))
ordered=sorted(((row['日期'],name,row) for name,data in batches.items() for row in data['文章']),key=lambda x:(x[0],x[2].get('时间',''),x[1],x[2]['序号']))
rows=[]
for date,name,row in ordered:
    title=escape(row['标题'])
    if row.get('原文','').startswith('https://mp.weixin.qq.com/s'):
        title=f'<a href="{escape(row["原文"],quote=True)}">{title}</a>'
    content_url=row.get('内容原文')
    if content_url and content_url!=row.get('原文') and content_url.startswith('https://mp.weixin.qq.com/s'):
        title+=f'<small><a href="{escape(content_url,quote=True)}">转发所指原文 · {escape(row["内容作者"])}</a></small>'
    if row.get('可读范围'):
        title+=f'<small>{escape(row["可读范围"])}</small>'
    media=''
    if row.get('成片'):
        media=f'<a class="play" href="{quote(name)}/{quote(row["成片"])}">播放</a>'
        if row.get('成片风格'):
            media+='<small>'+escape(row['成片风格'])+'</small>'
    if row.get('内容原文'):
        episode=scope/(('white' if name=='跨境白皮书' else 'inspection')+f'-{row["序号"]:03d}')
        script=episode/'source-lines.txt'
        plan=episode/'plan.json'
        belongs=(plan.is_file() and read(plan).get('source')==row['原文']) or (
            row['序号']==1 and ((name,date) in {('跨境白皮书','2025-01-02'),('检验检疫与跨境电商','2025-01-08')}))
        if belongs and script.is_file():
            paragraphs=''.join('<p>'+escape(t)+'</p>' for t in script.read_text('utf-8-sig').splitlines())
            media+=f'<details><summary>口播稿</summary>{paragraphs}</details>'
    rows.append(f'<tr data-account="{escape(name)}" data-title="{escape(row["标题"],quote=True)}" data-status="{row["状态"]}"><td>{date}</td><td>{escape(name)}<small>第 {row["序号"]} 篇</small></td><td>{title}</td><td>{row["状态"]}</td><td>{media}</td></tr>')
account_opts=''.join(f'<option>{escape(n)}</option>' for n in batches)
counts='　·　'.join(f'{escape(n)} {v["记录数"]} 条' for n,v in batches.items())
complete=sum(1 for _,_,r in ordered if r.get('成片'))
retired_count=sum(1 for _,_,r in ordered if r['状态']==RETIRED)
produced_count=complete+retired_count
skipped=sum(1 for _,_,r in ordered if r['状态']=='付费跳过')
summary=f'{counts}　·　已核验成片 {complete} 条　·　付费跳过 {skipped} 条'
if retired_count:summary+=f'　·　迭代版已清理 {retired_count} 条'
if produced_count+skipped<len(ordered):
    summary+='　·　逐篇按题材换风格'
page=f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>2025–2026 公众号制作目录</title>
<style>*{{box-sizing:border-box}}body{{margin:0;background:#f6f4ed;color:#26372e;font:16px/1.55 Inter,"Microsoft YaHei",sans-serif}}main{{max-width:1250px;margin:auto;padding:44px 28px}}h1{{font-size:clamp(26px,4vw,42px);margin:0}}p{{margin:9px 0 26px;color:#43584a}}.filters{{display:flex;gap:10px;flex-wrap:wrap;margin:15px 0}}select,input{{padding:10px 12px;border:1px solid #b3bbaf;border-radius:6px;background:white;color:#26372e;font:inherit}}input{{min-width:210px}}.table{{overflow:auto}}table{{border-collapse:collapse;width:100%;background:#fff}}th,td{{padding:13px 12px;text-align:left;border-bottom:1px solid #dbe0d6}}th{{background:#254736;color:white;font-size:14px}}td:nth-child(1),td:nth-child(4){{white-space:nowrap}}td:nth-child(2){{min-width:145px}}small{{display:block;color:#64736a}}a{{color:#17643f;text-underline-offset:3px}}.play{{font-weight:700}}details{{min-width:82px}}details[open]{{min-width:245px;max-width:400px}}summary{{cursor:pointer;color:#17643f}}details p{{margin:8px 0;font-size:14px}}[hidden]{{display:none!important}}</style>
<main><h1>2025–2026 公众号制作目录</h1><p>{summary}</p><div class="filters"><select id="account" aria-label="选择公众号"><option value="">全部公众号</option>{account_opts}</select><select id="status" aria-label="制作状态"><option value="">全部状态</option><option>已出片</option><option>已核对原文</option><option>已核对目录</option><option>待核转发或图文</option><option>付费跳过</option></select><input id="search" aria-label="搜索标题" placeholder="搜索文章标题"><output id="count"></output></div><div class="table"><table><thead><tr><th>发布日期</th><th>公众号</th><th>原文标题</th><th>当前状态</th><th>成片</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div></main>
<script>const entries=[...document.querySelectorAll("tbody tr")];const a=document.getElementById("account"),s=document.getElementById("status"),q=document.getElementById("search"),count=document.getElementById("count");function filter(){{let n=0;for(const row of entries){{const show=(!a.value||row.dataset.account===a.value)&&(!s.value||row.dataset.status===s.value)&&row.dataset.title.toLowerCase().includes(q.value.trim().toLowerCase());row.hidden=!show;if(show)n++;}}count.value=n+" 条";}}[a,s,q].forEach(e=>e.addEventListener("input",filter));filter();</script></html>'''
if retired_count:
    page=page.replace('<option>已出片</option>',f'<option>已出片</option><option>{RETIRED}</option>')
atomic_text(release/'文章目录.html',page)
print({k:(v['记录数'],v['最早'],v['最近']) for k,v in batches.items()},flush=True)
