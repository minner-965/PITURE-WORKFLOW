"""Generate a local, read-only index from the saved queue and episode artifacts."""
from pathlib import Path
import datetime,hashlib,html,json,os,re,sys,urllib.parse,tempfile,time,msvcrt,atexit
ROOT=Path(__file__).resolve().parent
# Serialize the entire read/build/publish cycle, including manual refreshes.
_lock=(ROOT/'.article-index.lock').open('a+b')
_lock.seek(0,2)
if _lock.tell()==0:_lock.write(b'0');_lock.flush()
for _attempt in range(300):
 _lock.seek(0)
 try:msvcrt.locking(_lock.fileno(),msvcrt.LK_NBLCK,1);break
 except OSError:
  if _attempt==299:raise RuntimeError('文章目录刷新锁等待超时')
  time.sleep(.1)
def _unlock():
 try:_lock.seek(0);msvcrt.locking(_lock.fileno(),msvcrt.LK_UNLCK,1)
 finally:_lock.close()
atexit.register(_unlock)
CODES={'xiaoma':'小马看跨境电商','kankan':'侃侃跨境那些事儿','analysis':'进口跨境分析','baixiaomiao':'跨境进口百晓喵'}
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def esc(s):return html.escape(str(s if s is not None else ''),quote=True)
def local(p):
 try:
  p=Path(p).resolve()
  return urllib.parse.quote(p.relative_to(ROOT.resolve()).as_posix(),safe='/') if p.is_file() else ''
 except (ValueError,OSError,TypeError):return ''
def link(label,url):return '<a href="'+esc(url)+'">'+esc(label)+'</a>' if url else '—'
def digest(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
def artifacts(ep,identity):
 result={'film':'','srt':'','script':'','state':'未生成成片','quality':'none'}
 if not ep.is_dir():return result
 try:
  plan=read(ep/'plan.json')
  if plan.get('articleId')!=identity:return {**result,'state':'工程身份待核'}
 except (OSError,ValueError,TypeError):return {**result,'state':'工程计划待核'}
 result.update(film=local(ep/'成片.mp4'),srt=local(ep/'成片.srt'),script=local(ep/'口播稿.md'))
 if not result['film']:return result
 result.update(state='已生成 · 机器核验待核',quality='video')
 try:
  proof=read(ep/'验收.json')
  fields=[('成片.mp4','filmSHA256'),('成片.srt','srtSHA256'),('口播稿.md','scriptSHA256'),('plan.json','planSHA256')]
  if not all(digest(ep/name)==proof[field] for name,field in fields):return {**result,'state':'已生成 · 验收哈希不一致'}
  result['state']='已生成 · 机器核验通过 · 人工试听待核'
  try:
   human=read(ep/'成片人工验收.json')
   if human.get('filmSHA256')==proof['filmSHA256'] and all(human.get(k) is True for k in ('opening','captions','ending','audio','visual_variety')) and str(human.get('notes','')).strip():result['state']='已生成 · 机器核验通过 · 人工验收有记录'
  except (OSError,ValueError,TypeError):pass
 except (OSError,ValueError,KeyError,TypeError):pass
 return result
queue=read(ROOT/'queue.json'); raw=queue.get('articles')
if not isinstance(raw,list):raise ValueError('queue.json 缺少 articles 数组')
# A selected author edition is associated by catalog identity, never title alone.
selected_by_id={}; duplicate_selected=set()
try:
 for entry in read(ROOT/'production-feed'/'sources.json').get('articles',[]):
  identity=entry.get('article_id')
  if identity in selected_by_id:duplicate_selected.add(identity)
  else:selected_by_id[identity]=entry
except (OSError,ValueError,TypeError,AttributeError):pass
def verified_author_source(a,bp,check):
 identity=a.get('id');code=a.get('account_key')
 if identity in duplicate_selected:return False
 try:
  entry=selected_by_id[identity];selection=entry['selected'];plan=read(bp/'plan.json')
  if (selection['kind']!='author_edition' or entry['article_id']!=identity or
      entry['account_key']!=code or entry['account']!=CODES[code] or
      a.get('account')!=entry['account'] or entry['title']!=a.get('title') or
      plan.get('articleId')!=identity or plan.get('account')!=entry['account'] or
      plan.get('title')!=entry['title'] or plan.get('source')!=selection['source_url']):return False
  base=(ROOT/'sources'/code/'public-index').resolve()
  receipt=Path(selection['receipt']).resolve();source=Path(selection['path']).resolve()
  if not receipt.is_relative_to(base) or not source.is_relative_to(base):return False
  data=read(receipt);records=data if isinstance(data,list) else [data];matches=[]
  for rec in records:
   if rec.get('source_url')!=selection['source_url'] or rec.get('title')!=entry['title']:continue
   if rec.get('wechat_original') is False:
    valid=(rec.get('catalog_id')==identity and rec.get('account_key')==code and rec.get('account')==entry['account'] and rec.get('body_sha256')==selection['sha256'])
    parent=receipt.parent
   elif rec.get('wechat_source') is False:
    valid=(bool(rec.get('verification')) and (rec.get('author')==entry['account'] or rec.get('account')==entry['account']))
    parent=base
   else:continue
   if valid and (parent/rec['text_path']).resolve()==source:matches.append(rec)
  if len(matches)!=1 or digest(source)!=selection['sha256'] or check.get('sourceSHA256')!=selection['sha256']:return False
  qa=read(bp/'worker-qa'/'验收.json')
  return (qa.get('filmSHA256')==check.get('filmSHA256') and qa.get('localDelivery') is True and
          qa.get('qr_hits')==0 and qa.get('humanListening') is False)
 except (OSError,ValueError,KeyError,TypeError):return False
rows=[];counts={name:0 for name in CODES.values()}
manifest=Path(r'F:\codex\WechatVideo\outputs\公众号系列\2025-2026\四个新公众号按发布时间\成片顺序.json')
try: old_numbers={x['id']:x['number'] for x in read(manifest).get('films',[])}
except (OSError,ValueError,KeyError,TypeError): old_numbers={}
# Queue order is authoritative, including its explicit same-day tie convention.
for a in raw:
 if not isinstance(a,dict) or a.get('in_range') is False:continue
 code=a.get('account_key');account=CODES.get(code,a.get('account') or code or '未知');counts[account]=counts.get(account,0)+1
 date=str(a.get('published_at') or '');known=a.get('in_range') is True
 ep=(ROOT/'episodes'/str(a.get('id') or '')).resolve()
 if not ep.is_relative_to((ROOT/'episodes').resolve()):raise ValueError('无效工程 ID')
 art=artifacts(ep,a.get('id')); body=local(a.get('body_path')) if a.get('body_path') else ''
 # Batch-produced projects join their article row only when the film and the
 # original source still match the machine QA; episode output has priority.
 if not art['film']:
  bp=(ROOT/'batch-projects'/str(a.get('id') or '')).resolve()
  if bp.is_relative_to((ROOT/'batch-projects').resolve()):
   try:
    check=read(bp/'批量机器核验.json');candidate=artifacts(bp,a.get('id'))
    source=Path(a.get('body_path') or '')
    source_ok=source.is_file() and check.get('sourceSHA256')==digest(source)
    author_ok=verified_author_source(a,bp,check) if not source_ok else False
    if (not (bp/'修订中').exists() and candidate['film'] and candidate['state'].startswith('已生成 · 机器核验通过')
        and check.get('filmSHA256')==digest(bp/'成片.mp4') and (source_ok or author_ok)
        and check.get('humanListening') is False):
     art=candidate
     if author_ok:art['state']+=' · 来源：署名作者专栏版（非微信正文）'
   except (OSError,ValueError,KeyError,TypeError):pass
 rows.append({'id':a.get('id'),'code':code,'number':old_numbers.get(a.get('id')),'scope_status':a.get('scope_status','日期待核'),'account':account,'title':str(a.get('title') or ''),'date':date,'precision':a.get('date_precision') or 'unknown','original':a.get('published_at_original') or '', 'origin':a.get('published_at_origin') or '', 'url':a.get('url') or '', 'body':body,**art})
stages=[]
for d in sorted((ROOT/'staging').glob('*')):
 if not d.is_dir():continue
 try:
  plan=read(d/'plan.json');x=artifacts(d,plan.get('articleId'))
  if x['film']:stages.append({'title':plan.get('title',''),'account':plan.get('account',''),'id':plan.get('articleId',''),**x})
 except (OSError,ValueError,TypeError):pass
columns=[]
archives={}
for code, archive_files in {'xiaoma':['amz123-column/archive.json','amz520-column/archive.json'],'kankan':['column-archive.json']}.items():
 base=ROOT/'sources'/code/'public-index'
 for name in archive_files:
  try:
   for a in read(base/name):
    if a.get('source_url') and a.get('text_path'):
     archives[a['source_url']]=local(base/a['text_path'])
  except (OSError,ValueError,TypeError):pass
for code,files in {'xiaoma':['amz123.json','amz520.json'],'kankan':['articles.json']}.items():
 for name in files:
  p=ROOT/'sources'/code/'public-index'/name
  if p.exists():
   for a in read(p):
    columns.append({'account':CODES[code],'title':a.get('title',''),'date':a.get('source_published_at',''),'url':a.get('url') or a.get('source_url'),'source':a.get('edition') or a.get('source') or name,'column_text':archives.get(a.get('url') or a.get('source_url'),'')})
# CLI editions are independently signed author editions, never WeChat bodies.
# Require the account, stable catalog identity, exact title, contained path and hash.
row_by_id={x['id']:x for x in rows}
cli_by_id={}; rejected_editions=0
for code in CODES:
 base=(ROOT/'sources'/code/'public-index'/'cli-editions').resolve()
 for receipt in sorted(base.glob('*.json')):
  try:
   rec=read(receipt);row=row_by_id[rec['catalog_id']]
   if rec['account_key']!=code or rec['account']!=CODES[code] or row['code']!=code or rec['title']!=row['title'] or rec.get('wechat_original') is not False:raise ValueError('identity mismatch')
   target=(base/rec['text_path']).resolve()
   if not target.is_relative_to(base) or not target.is_file() or digest(target)!=rec['body_sha256']:raise ValueError('invalid text or hash')
   source=urllib.parse.urlsplit(rec['source_url'])
   if source.scheme!='https' or not source.hostname:raise ValueError('invalid source URL')
   entry={'account':CODES[code],'title':rec['title'],'date':rec.get('site_date',''),'url':rec['source_url'],'source':'署名作者专栏版','column_text':local(target)}
   cli_by_id.setdefault(rec['catalog_id'],{})[rec['source_url']]=entry
   existing=next((c for c in columns if c['url']==rec['source_url']),None)
   if existing:
    if not existing['column_text']:existing['column_text']=entry['column_text']
   else:columns.append(entry)
  except (OSError,ValueError,KeyError,TypeError):rejected_editions+=1
# Source references remain separate from catalog rows; they establish neither
# official content nor original publication date.
references=[];seen_refs=set()
for code in CODES:
 for file in sorted((ROOT/'sources'/code/'public-index'/'cli-references').glob('*.json')):
  try:
   r=read(file);site=urllib.parse.urlsplit(r['source_url']);wx=urllib.parse.urlsplit(r['linked_official_url'])
   if (r['status']!='publisher_link_verified' or r['account']!=CODES[code] or
       site.scheme!='https' or not site.hostname or wx.scheme!='https' or wx.hostname!='mp.weixin.qq.com' or
       r.get('official_body_saved') is not False or r.get('official_date_verified') is not False):continue
   key=(r['source_url'],r['linked_official_url'])
   if key in seen_refs:continue
   seen_refs.add(key);references.append(r)
  except (OSError,ValueError,KeyError,TypeError):continue
# One row per publisher URL, even when the same source appeared in multiple indexes.
unique_columns={}
for c in columns:
 key=c.get('url') or (c['account'],c['title'],c['date'])
 if key not in unique_columns:unique_columns[key]=c
 elif not unique_columns[key]['column_text'] and c['column_text']:unique_columns[key]['column_text']=c['column_text']
columns=list(unique_columns.values())
columns.sort(key=lambda x:(x['date'] or '9999',x['title']))
by_title={}
for c in columns:
 if c['column_text']:by_title.setdefault((c['account'],c['title'].strip()),[]).append(c)
tr=[]
for x in rows:
 date=x['date'].replace('T',' ') if x['date'] else '待核';precision={'time':'分钟或更细','date':'仅日期','unknown':'未知'}.get(x['precision'],x['precision'])
 if x['precision']=='date' and x['date']:date=x['date'][:10];precision='客户端纽约日期，时分待核'
 elif x['precision']=='time' and x['original']: precision='北京时间；原显示 '+x['original']+'（'+x['origin']+'）'
 links=' · '.join(y for y in [link('播放成片',x['film']) if x['film'] else '',link('字幕 SRT',x['srt']) if x['srt'] else '',link('口播稿',x['script']) if x['script'] else ''] if y) or '—'
 matched={c['url']:c for c in by_title.get((x['account'],x['title'].strip()),[])}
 matched.update(cli_by_id.get(x['id'],{}))
 column_links=' · '.join(link('作者专栏正文',c['column_text']) for c in matched.values() if c['column_text'])
 if column_links:links += '<br><small>同标题仅供互校：</small>'+column_links
 tr.append('<tr data-account="%s" data-text="%s" data-date="%s" data-video="%s" data-body="%s" data-column="%s"><td>%s</td><td>%s</td><td>%s</td><td>%s<br><small>%s</small></td><td>%s · %s</td><td>%s</td><td>%s</td></tr>'%(esc(x['account']),esc((x['title']+' '+x['state']).lower()),esc(x['date']),int(bool(x['film'])),int(bool(x['body'])),int(bool(matched)),f"{x['number']:03d}" if x['number'] else '待定',esc(x['account']),esc(x['title']),esc(date),esc(precision),link('微信原文（联网）',x['url']),link('本地正文',x['body']),esc(x['state']+' · '+x['scope_status']),links))
ct=['<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>'%(esc(x['account']),esc(x['title']),esc(x['date'] or '未知'),esc(x['source']),(link('站内文章（联网）',x['url'])+' · '+link('专栏本地正文',x['column_text']))) for x in columns]
rt=['<tr><td>%s</td><td>%s</td><td>%s</td><td>%s · %s</td></tr>'%(esc(x['account']),esc(x.get('source_page_title','')),esc(x.get('account_match_basis','')),link('公开来源页（联网）',x['source_url']),link('所指微信链接（联网）',x['linked_official_url'])) for x in references]
st=['<tr><td>%s</td><td>%s</td><td>%s</td><td>%s · %s</td></tr>'%(esc(x['account']),esc(x['title']),esc(x['state']),link('播放暂存片',x['film']),link('字幕 SRT',x['srt'])) for x in stages]
summary='　'.join(esc(k)+' '+str(v)+'条（含待核）' for k,v in counts.items())
playlist=Path(r'F:\codex\WechatVideo\outputs\公众号系列\2025-2026\四个新公众号按发布时间\按顺序播放.m3u8')
try:playlist_link=link('▶ 按发布时间连播',urllib.parse.quote(os.path.relpath(playlist,ROOT).replace('\\','/'),safe='/')) if playlist.is_file() else ''
except ValueError:playlist_link=''
page='''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>四号文章目录</title><style>body{font:15px/1.6 system-ui,"Microsoft YaHei",sans-serif;background:#f4f6fa;color:#192634;margin:0}main{max-width:1600px;margin:auto;padding:26px}h1{margin:0}p{color:#4e6070}section,details{background:white;border-radius:12px;padding:20px;margin:18px 0;box-shadow:0 2px 12px #1c34400d}input,select,button{font:inherit;padding:8px;border:1px solid #bdcbd2;border-radius:6px;margin:4px}table{width:100%;border-collapse:collapse}th,td{text-align:left;vertical-align:top;padding:10px;border-bottom:1px solid #e5eaed}th{background:#f1f5f6;position:sticky;top:0}a{color:#075fa5}small{color:#677887}summary{cursor:pointer;font-weight:bold}.wrap{overflow:auto;max-height:75vh}tr[hidden]{display:none}@media(max-width:700px){main{padding:12px}table{min-width:1000px}}</style></head><body><main><h1>四号文章目录</h1>PLAYLIST<p>内部资料 · 生成于 GEN。页面本地打开；仅点击“联网”来源才访问外部。已有归集影片保留原编号；其余文章不预先编号。边界日期待核项单列在目录中，不进入制片。</p><section><strong>微信目录 TOTAL 条（含待核边界） · 已生成视频 FILMCOUNT 条 · 已存微信正文 BODYCOUNT 条 · 有作者专栏正文 COLUMNBODYCOUNT 条</strong><p>COUNTS</p><p>小马、侃侃仅新收集 2026 年及保留已存 2025 正文；另两号覆盖 2025–2026 年。日期以北京时间判断，边界待核项不纳入可制作统计。按队列顺序排列；同日依队列记录的时间或目录约定。机器核验和人工试听分别标明。</p><input id="q" placeholder="搜索标题或状态"><select id="account"><option value="">全部账号</option>OPTIONS</select><select id="availability"><option value="">全部内容</option><option value="video">已有成片</option><option value="body">已有微信正文</option><option value="column">已有作者专栏正文</option></select><label>从 <input type="date" id="from"></label><label>至 <input type="date" id="to"></label><button id="reverse">切换顺序</button><span id="visible"></span><div class="wrap"><table><thead><tr><th>顺序</th><th>账号</th><th>文章</th><th>原发布日期 / 精度</th><th>来源</th><th>状态</th><th>作品</th></tr></thead><tbody id="items">ROWS</tbody></table></div></section><details open><summary>后期暂存（STAGECOUNT 条，不计作已排定作品）</summary><p>暂存独立列出，等待按实际队列顺序归集；无总番号。</p><div class="wrap"><table><thead><tr><th>账号</th><th>标题</th><th>状态</th><th>文件</th></tr></thead><tbody>STAGES</tbody></table></div></details><details><summary>公开页面链接到微信（REFERENCECOUNT 条）</summary><p>以下为公开页面所指的微信链接，原发时间和正文待核；不计入微信正文。</p><div class="wrap"><table><thead><tr><th>账号</th><th>公开页面题名</th><th>账号核对依据</th><th>链接</th></tr></thead><tbody>REFERENCES</tbody></table></div></details><details><summary>公开作者专栏对照（COLUMNCOUNT 条，不计入微信目录）</summary><p>以下是第三方站内日期和专栏正文，不代表已核微信原发时间或微信正文；同标题仅供互校。</p><div class="wrap"><table><thead><tr><th>账号</th><th>标题</th><th>专栏日期</th><th>来源</th><th>链接</th></tr></thead><tbody>COLUMNS</tbody></table></div></details><p>刷新：双击同目录“刷新文章目录.cmd”。仅重新读取本地资料并生成本页，不修改队列和成片。</p></main><script>const q=document.querySelector('#q'),account=document.querySelector('#account'),availability=document.querySelector('#availability'),body=document.querySelector('#items'),counter=document.querySelector('#visible');const from=document.querySelector('#from'),to=document.querySelector('#to');function update(){let n=0;for(const r of body.rows){let date=r.dataset.date.slice(0,10);let ok=(!account.value||r.dataset.account===account.value)&&r.dataset.text.includes(q.value.trim().toLowerCase())&&(!availability.value||r.dataset[availability.value]==='1')&&(!from.value||(date&&date>=from.value))&&(!to.value||(date&&date<=to.value));r.hidden=!ok;if(ok)n++}counter.textContent='显示 '+n+' 条'}q.oninput=update;account.onchange=update;availability.onchange=update;from.onchange=update;to.onchange=update;document.querySelector('#reverse').onclick=()=>{[...body.rows].reverse().forEach(r=>body.appendChild(r));update()};update()</script></body></html>'''
values={'GEN':'__ARTICLE_INDEX_GENERATED_AT__','TOTAL':str(len(rows)),'FILMCOUNT':str(sum(bool(x['film']) for x in rows)),'BODYCOUNT':str(sum(bool(x['body']) for x in rows)),'COLUMNBODYCOUNT':str(sum(bool(cli_by_id.get(x['id']) or by_title.get((x['account'],x['title'].strip()))) for x in rows)),'REFERENCECOUNT':str(len(references)),'REFERENCES':''.join(rt),'COUNTS':summary,'OPTIONS':''.join('<option>'+esc(x)+'</option>' for x in CODES.values()),'ROWS':''.join(tr),'STAGECOUNT':str(len(stages)),'STAGES':''.join(st),'COLUMNCOUNT':str(len(columns)),'COLUMNS':''.join(ct),'PLAYLIST':('<p>'+playlist_link+'</p>') if playlist_link else ''}
# Substitute fixed tokens without interpreting data that may contain another token.
page=re.sub(r'\b(?:GEN|TOTAL|FILMCOUNT|BODYCOUNT|COLUMNBODYCOUNT|REFERENCECOUNT|REFERENCES|COUNTS|OPTIONS|ROWS|STAGECOUNT|STAGES|COLUMNCOUNT|COLUMNS|PLAYLIST)\b',lambda m:values[m.group()],page)
# Compare semantic content before inserting the generation timestamp. A saved
# digest protects against manual or partial edits to the displayed file.
semantic=hashlib.sha256(page.encode('utf8')).hexdigest();target=ROOT/'文章目录.html';state_file=ROOT/'文章目录.状态.json'
try:state=read(state_file)
except (OSError,ValueError,TypeError):state={}
unchanged=target.is_file() and state.get('semantic_sha256')==semantic and state.get('output_sha256')==digest(target)
if not unchanged:
 page=page.replace('__ARTICLE_INDEX_GENERATED_AT__',datetime.datetime.now().strftime('%Y-%m-%d %H:%M'))
 def atomic(path,content):
  tmp=None
  try:
   with tempfile.NamedTemporaryFile('wb',dir=path.parent,prefix='.article-index-',suffix='.tmp',delete=False) as f:
    tmp=Path(f.name);f.write(content);f.flush();os.fsync(f.fileno())
   for attempt in range(100):
    try:os.replace(tmp,path);break
    except PermissionError:
     if attempt==99:raise
     time.sleep(.02)
  finally:
   if tmp:tmp.unlink(missing_ok=True)
 output=page.encode('utf8');atomic(target,output)
 atomic(state_file,(json.dumps({'semantic_sha256':semantic,'output_sha256':hashlib.sha256(output).hexdigest()},ensure_ascii=False,indent=2)+'\n').encode('utf8'))
print(json.dumps({'refresh':'unchanged' if unchanged else 'updated','wechat_counts':counts,'total':len(rows),'column_count':len(columns),'body_links':sum(bool(x['body']) for x in rows),'episode_films':sum(bool(x['film']) for x in rows),'staging_films':len(stages),'author_body_rows':sum(bool(cli_by_id.get(x['id']) or by_title.get((x['account'],x['title'].strip()))) for x in rows),'references':len(references),'rejected_cli_editions':rejected_editions},ensure_ascii=False))
if '--open' in sys.argv:os.startfile(ROOT/'文章目录.html')
