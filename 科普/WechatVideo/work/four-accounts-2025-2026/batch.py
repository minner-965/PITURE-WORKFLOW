"""Four-account resumable production of source-backed, editorially prepared plans.
Only writes its own batch projects and records. Never signs a human review.
"""
import argparse, hashlib, json, os, re, shutil, subprocess, sys, tempfile, time
from contextlib import contextmanager,nullcontext
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import parse_qs,urlsplit
import msvcrt
ROOT=Path(__file__).resolve().parent
WECHAT=ROOT.parents[1]; SCOPE=WECHAT/'work/account-series/2025-2026'; MATRIX=WECHAT.parent/'矩阵制片'; PY=WECHAT/'_kit/runtime/python/python.exe'; PROJECTS=ROOT/'batch-projects'; STATE=ROOT/'batch-state.json'
sys.path.insert(0,str(ROOT))
# Python's standard queue can already occupy sys.modules; load the sibling by filename.
import importlib.util
spec=importlib.util.spec_from_file_location('four_account_queue',ROOT/'queue.py');q=importlib.util.module_from_spec(spec);spec.loader.exec_module(q)
def read(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def digest(p):
 h=hashlib.sha256()
 with Path(p).open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
def write(p,data):
 p.parent.mkdir(parents=True,exist_ok=True)
 with tempfile.NamedTemporaryFile('w',encoding='utf8',dir=p.parent,delete=False,prefix='.batch-',suffix='.tmp') as f:
  json.dump(data,f,ensure_ascii=False,indent=2);f.write('\n');tmp=Path(f.name)
 try:os.replace(tmp,p)
 finally:tmp.unlink(missing_ok=True)
@contextmanager
def lock():
 ROOT.mkdir(exist_ok=True);p=ROOT/'batch.lock'
 with p.open('a+b') as f:
  if f.tell()==0:f.write(b'0');f.flush()
  f.seek(0)
  try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
  except OSError:raise ValueError('批量制片已在运行')
  try:yield
  finally:f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
@contextmanager
def episode_lock(ep):
 ep=Path(ep);ep.mkdir(parents=True,exist_ok=True)
 with (ep/'production.lock').open('a+b') as f:
  if f.tell()==0:f.write(b'0');f.flush()
  f.seek(0)
  try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
  except OSError:raise ValueError('该工程正在制作')
  try:yield
  finally:f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)

def proof_ok(ep,item):
 try:
  p=read(ep/'plan.json');v=read(ep/'验收.json')
  if p.get('articleId')!=item['id'] or p.get('account')!=item['account']:return False
  return all(digest(ep/name)==v[field] for name,field in [('成片.mp4','filmSHA256'),('成片.srt','srtSHA256'),('口播稿.md','scriptSHA256'),('plan.json','planSHA256')])
 except (OSError,KeyError,ValueError,TypeError):return False
def batch_verified(ep,item):
 try:
  report=read(ep/'批量机器核验.json')
  if (ep/'创作方向.json').is_file():
   review=read(ep/'创作复核.json')
   if review.get('verification')!='passed' or review.get('filmSHA256')!=report.get('filmSHA256') or digest(ep/'music.wav')!=review.get('musicSHA256'):return False
  return proof_ok(ep,item) and report.get('filmSHA256')==digest(ep/'成片.mp4') and report.get('sourceSHA256')==digest(item['body_path']) and report.get('humanListening') is False and (not (ep/'visual.css').exists() or report.get('visualStyleSHA256')==digest(ep/'visual.css'))
 except (OSError,TypeError,KeyError,ValueError):return False
def owned_elsewhere(item):
 # Do not modify other agents' work, even if it is currently incomplete.
 for parent in (ROOT/'episodes',ROOT/'staging'):
  for d in parent.glob('*'):
   if not d.is_dir():continue
   if d.name==item['id']:return d
   try:
    p=read(d/'plan.json')
    if p.get('articleId')==item['id']:return d
   except (OSError,ValueError,TypeError):pass
   query=parse_qs(urlsplit(item.get('url') or '').query)
   if query.get('mid') and query.get('idx') and d.name==f"{item['account_key']}-{query['mid'][0]}-{query['idx'][0]}":return d
 return None
def rows_now():
 # Compute from current source registry without mutating the old queue or evidence files.
 old=q.coverage;q.coverage=lambda *_:False
 try: rows,issues=q.collect()
 finally:q.coverage=old
 return [x for x in rows if x['in_range'] is True],issues
def snapshot():
 rows,issues=rows_now(); out=[]
 for i,x in enumerate(rows,1):
  other=owned_elsewhere(x);ep=PROJECTS/x['id']; b=x.get('body_path'); body=Path(b) if b else None
  if other and proof_ok(other,x): state='已有成片'
  elif other:state='其他工程进行中'
  elif batch_verified(ep,x):state='本批已生成'
  elif proof_ok(ep,x):state='待自动复核'
  elif not body or not body.is_file() or not body.stat().st_size:state='正文缺失'
  elif x.get('identity_ambiguous'):state='身份待核'
  elif (ep/'editor-draft'/'编稿待处理.json').is_file() and not (ep/'plan.json').is_file():state='待处理'
  elif not (ep/'plan.json').is_file():state='待编稿和选材'
  elif not (ep/'batch-direction.json').is_file():state='待事实与素材依据'
  else:state='待预检'
  out.append({'position_hint':i,'id':x['id'],'account':x['account'],'title':x['title'],'date':x['published_at'],'state':state,'project':str(ep),'source':x,'other':str(other) if other else None})
 return out,issues
def extract_paragraphs(ep,item):
    """Index literal source paragraphs, not model-authored claims or a renderable plan."""
    path=Path(item['body_path']);body=path.read_text(encoding='utf-8-sig')
    paragraphs=[]
    promo=re.compile(r'二维码|扫码|https?://|www\.|微信号|加我微信|报名|客服|广告|赞助|加入.{0,4}群|小程序',re.I)
    for n,raw in enumerate(body.splitlines(),1):
        line=raw.strip()
        if len(line)<18 or promo.search(line):continue
        tags=[]
        if re.search(r'海关|监管|查扣|处罚|判决|税务|药监|非法|违法|成分|疾病',line):tags.append('监管或健康，须核一手来源')
        if re.search(r'\d|[零一二三四五六七八九十百千万亿]+(?:年|月|日|件|元|比索|印尼盾|%)',line):tags.append('含数字或时间，须核口径')
        paragraphs.append({'line':n,'text':line,'risk':tags})
    target=ep/'原文段落索引.json'
    if target.exists() and read(target).get('sourceSHA256')!=digest(path):raise ValueError('原文已变，保留旧索引待核')
    write(target,{'sourceSHA256':digest(path),'source':item['url'],'status':'逐段摘录；并非事实确认或成片计划','paragraphs':paragraphs})
    return len(paragraphs)

def draft(ep,item):
    # Reuse the installed grounded editorial model, but keep its draft separate
    # from the renderable plan until visuals and claims are actually resolved.
    body=Path(item['body_path']).read_text(encoding='utf-8-sig')
    if len(re.sub(r'\s+','',body))<100:raise ValueError('原文过短，不能据此生成草稿')
    if not q.urlkey(item.get('url')):raise ValueError('缺可验证的微信原文链接')
    target=ep/'editor-draft';target.mkdir(parents=True,exist_ok=True)
    if (target/'plan.json').exists():raise ValueError('草稿已存在；保留原稿，不自动覆盖')
    sys.path.insert(0,str(SCOPE));import editor
    extracts=editor.evidence_passages(editor.excerpt(body))
    excluded=re.compile(r'https?://|www\.|二维码|扫码|微信号|加我微信|关注我|报名|客服|广告|赞助|群聊',re.I)
    extracts={k:v for k,v in extracts.items() if not excluded.search(v)}
    write(target/'原文候选片段.json',{'sourceSHA256':digest(item['body_path']),'note':'只作内部依据候选；仍需保留原文主体、时间和条件核对，不自动保证真实性。','passages':extracts})
    src={'text':body,'title':item['title'],'publisher':item['account'],'url':item['url'],'preview':False}
    row={'日期':item['published_at'][:10],'序号':1,'原文':item['url']}
    with editor.writing_session():
        editor.write_plan(target,row,item['account'],src,'只依据原文；历史政策必须注明当时时点；不得出现网址、二维码、扫码、第三方品牌和未经证实的经营效果。')
    write(target/'草稿状态.json',{'sourceSHA256':digest(item['body_path']),'status':'模型草稿，待事实核对、分镜与素材设计；不可直接渲染','notHumanReview':True})

def public_text(plan):
 def walk(v):
  if isinstance(v,str):yield v
  elif isinstance(v,list):
   for x in v:yield from walk(x)
  elif isinstance(v,dict):
   for k,x in v.items():
    if k not in ('source','references','evidenceUrl','media','libraryPath','articleId','account','title','evidence','evidenceQuote','sourcePath'):yield from walk(x)
 yield from walk(plan)
def verified_author_edition(item,source):
 try:
  selected=item['_source_selection'];root=(ROOT/'sources'/item['account_key']/'public-index').resolve();receipt=Path(selected['receipt']).resolve()
  if not receipt.is_relative_to(root) or not receipt.is_file() or digest(source)!=selected['sha256']:return False
  data=read(receipt);entries=data if isinstance(data,list) else [data]
  matches=[]
  for rec in entries:
   if rec.get('source_url')!=item['url'] or rec.get('title')!=item['title']:continue
   if rec.get('wechat_original') is False:
    valid=rec.get('catalog_id')==item['id'] and rec.get('account_key')==item['account_key'] and rec.get('account')==item['account'] and rec.get('body_sha256')==selected['sha256']
    base=receipt.parent
   elif rec.get('wechat_source') is False:
    valid=(rec.get('author')==item['account'] or rec.get('account')==item['account']) and bool(rec.get('verification'))
    base=root
   else:continue
   if valid and (base/rec['text_path']).resolve()==source.resolve() and source.resolve().is_relative_to(root):matches.append(rec)
  return len(matches)==1
 except (OSError,KeyError,ValueError,TypeError):return False

def check_layout_contract(ep,plan):
 # Invoke the same source resolver and markup/pair validation used by layout.py.
 skill=WECHAT.parent/'.agents/skills/wanwuhui-science-video/scripts'
 if str(skill) not in sys.path:sys.path.insert(0,str(skill))
 import layout
 previous=os.environ.get('WW_MEDIA_ROOT');os.environ['WW_MEDIA_ROOT']=str(WECHAT/'_kit/materials')
 try:
  for i,scene in enumerate(plan.get('scenes') or [],1):
   if scene.get('media'):
    path=layout.source_path(Path(ep),scene)
    if not path.is_file():raise ValueError(f'第{i}镜的来源文件已移动')
 finally:
  if previous is None:os.environ.pop('WW_MEDIA_ROOT',None)
  else:os.environ['WW_MEDIA_ROOT']=previous

def preflight(ep,item):
 p=read(ep/'plan.json');b=read(ep/'batch-direction.json');source=Path(item['body_path']);body=source.read_text(encoding='utf-8-sig')
 if (b.get('generatedBy')=='source_extractive_v1' and '按文章主题生成两张不同几何示意' in b.get('visualDifference','') and item['id']!='four-9dfd60ca010b35941c84'):
  raise ValueError('旧版通用方案待重新策划：保留原计划和素材，不作为已审计划自动重做')
 if len(re.sub(r'\s+','',body))<100:raise ValueError('原文过短，不能当作完整正文')
 if b.get('bodySHA256')!=digest(source):raise ValueError('原文已变化，需重新核对编稿依据')
 if any(p.get(k)!=item[v] for k,v in [('articleId','id'),('account','account'),('title','title')]):raise ValueError('计划身份与目录不符')
 if item.get('_source_kind')=='author_edition':
  # Explicit independent-source provenance; never present it as WeChat text.
  if p.get('source')!=item.get('url') or not verified_author_edition(item,source):raise ValueError('作者专栏来源身份、收据或正文哈希未能核实')
  if not b.get('sourceKind')=='author_edition':raise ValueError('作者专栏须在分镜注明独立作者版')
 else:
  if not q.urlkey(p.get('source')) or q.urlkey(p.get('source'))!=q.urlkey(item.get('url')):raise ValueError('缺少对应的微信规范原文链接')
 check_layout_contract(ep,p)
 scenes=p.get('scenes') or [];evidence=b.get('sceneEvidence') or []
 if len(scenes)<4 or len(evidence)!=len(scenes):raise ValueError('需至少四镜并逐镜记录依据')
 for i,e in enumerate(evidence):
  if not isinstance(e,dict) or not str(e.get('purpose','')).strip():raise ValueError(f'第{i+1}镜缺少用途')
  if e.get('kind')=='article':
   quote=str(e.get('quote') or '').strip()
   if len(quote)<8 or quote not in body:raise ValueError(f'第{i+1}镜依据不是原文中的实质片段')
  elif e.get('kind')=='company':
   reference=str(e.get('sourcePath') or '').strip();quote=str(e.get('quote') or '').strip()
   if not reference or not quote:raise ValueError(f'第{i+1}镜公司事实缺少证据路径和原文')
   ref=Path(reference)
   if not ref.is_absolute():ref=(ep/ref).resolve()
   if not ref.is_file() or quote not in ref.read_text(encoding='utf-8-sig'):raise ValueError(f'第{i+1}镜公司事实无法核对')
  elif e.get('kind')=='editorial':
   if not str(e.get('rationale') or '').strip():raise ValueError(f'第{i+1}镜编辑建议缺少推导说明')
  else:raise ValueError(f'第{i+1}镜来源类别未标明')
 if sum(e.get('kind')=='article' for e in evidence)<2:raise ValueError('至少两镜须有可核原文依据')
 forms=[sc.get('form',p.get('form')) for sc in scenes]
 # Regulatory report videos must document the four visual comparisons; file
 # hashes alone cannot establish that adjacent episodes look different.
 comparison=b.get('adjacentVisualComparison')
 if re.search(r'海关|查扣|非法化妆品|监管通报',item['title']) and not comparison:
  raise ValueError('同类通报须记录相邻作品的开场、顺序、数据图形和色板比较')
 if comparison:
  keys=('opening','sceneOrder','dataGraphic','palette')
  if not all(isinstance(comparison.get(k),dict) and all(str(comparison[k].get(z,'')).strip() for z in ('previous','current')) for k in keys):raise ValueError('相邻视觉比较四项须记录前后实际设计')
  if comparison['sceneOrder']['current']!='→'.join(forms):raise ValueError('相邻比较的当前场景顺序与计划不一致')
  if all(comparison[k]['previous']==comparison[k]['current'] for k in keys):raise ValueError('相邻作品的开场、顺序、数据图形和色板全部一致，应重新编排')
 allrows,_=rows_now();prior=[]
 for prev in allrows:
  if prev['id']==item['id']:break
  directory=owned_elsewhere(prev) or PROJECTS/prev['id']
  if directory.is_dir() and proof_ok(directory,prev):prior.append(directory)
 if not str(p.get('treatment') or '').strip() or not str(b.get('visualDifference') or '').strip():raise ValueError('需记录本篇讲法及与近期作品差异')
 sourcepaths=[]
 for sc in scenes:
  if sc.get('media'):
   local=(ep/sc['media']).resolve(); lib=WECHAT/'_kit/materials'/str(sc.get('libraryPath') or '')
   f=local if local.is_file() else lib
   if not f.is_file():raise ValueError('分镜原始素材不存在')
   sourcepaths.append(f)
 if sourcepaths and len({digest(x) for x in sourcepaths})<2:raise ValueError('引用素材时至少选择两段独立原片，并记录真实路径')
 # Known footage families contain different files of the same action or scene;
 # path/hash-only uniqueness does not establish visual variety.
 def action_group(sc):
  name=(str(sc.get('libraryPath') or '')+' '+str(sc.get('media') or '')).replace('\\','/')
  if '合作画面' in name:return '握手'
  if '海运港口' in name:return '港口'
  return ''
 groups=[action_group(sc) for sc in scenes];groups=[g for g in groups if g]
 if len(groups)!=len(set(groups)):raise ValueError('同片重复相同动作组，应替换镜头')
 recent=set()
 for oldep in prior[-5:]:
  try:recent.update(action_group(sc) for sc in read(oldep/'plan.json').get('scenes',[]))
  except (OSError,ValueError,TypeError):continue
 repeated=set(groups)&recent
 if repeated:raise ValueError('近期动作组冷却中：'+','.join(sorted(repeated)))

 # Check already-written other plans as reservations too. This complements
 # (and never replaces) the locked shared ledger's hash/fingerprint audit.
 selected=[x.resolve() for x in sourcepaths]
 plans=[p for parent in (ROOT/'episodes',ROOT/'staging',PROJECTS) for p in parent.glob('*/plan.json')]
 plans.sort(key=lambda p:p.stat().st_mtime if p.exists() else 0,reverse=True)
 for otherplan in plans[:40]:
  if otherplan.parent.resolve()==ep.resolve():continue
  try:
   other=read(otherplan)
   if other.get('articleId')==item['id']:continue
   for sc in other.get('scenes',[]):
    if not sc.get('media'):continue
    candidate=(otherplan.parent/sc['media']).resolve()
    if not candidate.is_file() and sc.get('libraryPath'):candidate=(WECHAT/'_kit/materials'/sc['libraryPath']).resolve()
    if not candidate.is_file():continue
    for chosen in selected:
     if candidate==chosen or (candidate.stat().st_size==chosen.stat().st_size and digest(candidate)==digest(chosen)):
      raise ValueError('素材已在近期另一工程计划中预留：'+str(candidate)+'；工程 '+str(otherplan.parent))
  except (OSError,KeyError,TypeError,json.JSONDecodeError):continue
 forbidden=re.compile(r'https?://|www\.|[\w-]+\.(?:com|cn|net|org|io)\b|二维码|扫码|掃碼|网页|網址|网址',re.I)
 if any(forbidden.search(x) for x in public_text(p)):raise ValueError('公开画面或口播含网址、网页或扫码文字')
 return p,b
def asr(ep):
 # Reuse the installed SenseVoice QA: no claim of human listening.
 env=dict(os.environ,PYTHONPATH=str(WECHAT/'work/revision-tools/pylib'),PYTHONUTF8='1')
 takes=sorted((ep/'takes').glob('[0-9][0-9].wav'));plan=read(ep/'plan.json');lines=[line for s in plan['scenes'] for line in s['lines']]
 if len(takes)!=len(lines):raise ValueError('语音句数与计划不一致')
 script=WECHAT/'work/account-series/chronicle/check_speech.py'
 subprocess.run([str(PY),'-X','utf8',str(script),*[str(x) for x in takes]],env=env,check=True)
 norm=lambda s:''.join(c for c in s.lower() if c.isalnum())
 result=[]
 number_tokens=lambda s: re.findall(r'[零〇一二两三四五六七八九十百千万亿点0-9]+', norm(s))
 for take,expected in zip(takes,lines):
  got=read(take.with_suffix('.asr.json')).get('text','');ratio=SequenceMatcher(None,norm(expected),norm(got),autojunk=False).ratio()
  missing_numbers=[n for n in number_tokens(expected) if n not in norm(got)]
  result.append({'text':expected,'recognized':got,'similarity':round(ratio,4),'missingNumberTokens':missing_numbers})
 write(ep/'机器识别复核.json',{'engine':'SenseVoice，本地自动转写；非人耳试听','lines':result})
 if any(x['similarity']<.8 or x['missingNumberTokens'] for x in result):raise ValueError('自动识别存在较大差异或数字未完整识别；保留工程检查重录')
def visual_record(ep,item):
    """Make local comparison contact sheets from verified MP4s, never edit prior projects."""
    ep=Path(ep).resolve(); rows,_=rows_now();prior=[]
    for x in rows:
        if x['id']==item['id']:break
        candidate=owned_elsewhere(x) or PROJECTS/x['id']
        if candidate.is_dir() and proof_ok(candidate,x):prior.append((candidate,x))
    pairs=[('current',ep,item)]
    if prior:pairs.insert(0,('previous',prior[-1][0],prior[-1][1]))
    out=ep/'实帧对照';out.mkdir(exist_ok=True);records=[]
    ff=WECHAT/'work/hyperframes-tools/ffmpeg/bin/ffmpeg.exe'
    for label,project,entry in pairs:
        film=project/'成片.mp4'
        try:
            timing=read(project/'timing.json');scenes=timing.get('scenes',[])
            frames=[round((float(x['start'])+float(x['end']))*15) for x in scenes[:6]]
        except (OSError,ValueError,TypeError,KeyError):frames=[]
        if not frames:
            probe=ff.with_name('ffprobe.exe')
            meta=json.loads(subprocess.check_output([str(probe),'-v','error','-show_format','-of','json',str(film)]))
            duration=float(meta['format']['duration']);frames=[round(duration*30*(i+.5)/6) for i in range(6)]
        select='+'.join('eq(n,%d)'%n for n in frames)
        sheet=out/(label+'.jpg')
        subprocess.run([str(ff),'-v','error','-i',str(film),'-vf',f"select='{select}',scale=270:480,tile=3x2",'-frames:v','1','-y',str(sheet)],check=True)
        records.append({'role':label,'articleId':entry['id'],'film':str(film),'filmSHA256':digest(film),'contactSheet':str(sheet),'frames':frames})
    write(ep/'相邻视觉实帧.json',{'note':'抽帧仅供视觉比较；不是人工试听或完整审片','films':records})
    return records

def compact(ep,item):
    # Delete only known regenerable intermediates inside our own batch project,
    # after checking final artifacts and machine proof. Never recurse or touch source media.
    ep=Path(ep).resolve()
    if not ep.is_relative_to(PROJECTS.resolve()) or not batch_verified(ep,item):
        raise ValueError('仅能清理本批已通过机器核验的工程')
    plan=read(ep/'plan.json');protected=set()
    for scene in plan.get('scenes',[]):
        if scene.get('media'):protected.add((ep/scene['media']).resolve())
        if scene.get('libraryPath'):protected.add((WECHAT/'_kit/materials'/scene['libraryPath']).resolve())
    candidates=[ep/'picture.mp4']
    if not (ep/'创作复核.json').is_file():
        candidates.append(ep/'music.wav')
    for folder,patterns in ((ep/'dry',('line_*.wav',)),(ep/'film/assets',('shot-*.mp4','still-*.jpg','still-*.jpeg','still-*.png','still-*.webp'))):
        if folder.is_dir():
            for pattern in patterns:candidates.extend(folder.glob(pattern))
    removed=[];total=0
    for f in candidates:
        f=f.resolve()
        if not f.is_relative_to(ep) or f in protected or not f.is_file():continue
        size=f.stat().st_size;f.unlink();total+=size;removed.append({'path':str(f.relative_to(ep)),'bytes':size})
    write(ep/'临时文件清理.json',{'sourceSHA256':digest(item['body_path']),'filmSHA256':digest(ep/'成片.mp4'),'removed':removed,'bytes_freed':total,'retained':'原文原路径、计划、成片、字幕、口播、旁白、逐句录音、分镜、素材来源及机器识别记录'})
    return total
def backup_visual(ep,item):
    ep=Path(ep);dest=ep/'视觉修订备份'
    if dest.exists():raise ValueError('视觉修订备份已存在；保留现有证据，不覆盖')
    oldplan=ep/'plan.json'
    if not batch_verified(ep,item):
        # A previously edited visual plan can still be backed up only if a
        # byte-exact original plan is supplied and every prior proof matches.
        oldplan=ep/'续渲原计划.json'
        proof=read(ep/'验收.json');qa=read(ep/'批量机器核验.json');original=read(oldplan)
        if (digest(oldplan)!=proof['planSHA256'] or original.get('articleId')!=item['id'] or original.get('account')!=item['account']
            or qa.get('filmSHA256')!=proof['filmSHA256'] or qa.get('sourceSHA256')!=digest(item['body_path']) or qa.get('humanListening') is not False
            or any(digest(ep/n)!=proof[k] for n,k in [('成片.mp4','filmSHA256'),('成片.srt','srtSHA256'),('口播稿.md','scriptSHA256')])):
            raise ValueError('旧计划或验收证据不匹配，不能建立视觉修订备份')
    dest.mkdir()
    shutil.copy2(oldplan,dest/'plan.json')
    for name in ('timing.json','narration.wav','成片.mp4','成片.srt','口播稿.md','验收.json','批量机器核验.json','机器识别复核.json'):
        shutil.copy2(ep/name,dest/name)
    write(dest/'备份记录.json',{'sourceSHA256':digest(item['body_path']),'filmSHA256':digest(dest/'成片.mp4'),'narrationSHA256':digest(dest/'narration.wav')})
    return dest

def verify_reused_voice(ep,item):
    ep=Path(ep);old=ep/'视觉修订备份';p=read(ep/'plan.json');previous=read(old/'plan.json');timing=read(old/'timing.json');record=read(old/'备份记录.json');qa=read(old/'批量机器核验.json');asr_report=read(old/'机器识别复核.json');proof=read(old/'验收.json')
    def script(plan):return [line for sc in plan['scenes'] for line in sc['lines']]
    current=script(p)
    if current!=script(previous) or current!=[c['text'] for c in timing['cues']] or current!=[c['text'] for c in asr_report['lines']]:raise ValueError('口播或字幕文字变化，不能复用旧录音')
    if record['sourceSHA256']!=digest(item['body_path']) or qa['sourceSHA256']!=record['sourceSHA256']:raise ValueError('正文变化，不能复用旧录音验收')
    if record['narrationSHA256']!=digest(old/'narration.wav') or record['narrationSHA256']!=digest(ep/'narration.wav') or timing['narrationSHA256']!=record['narrationSHA256']:raise ValueError('旁白哈希不一致')
    for filename,key in [('plan.json','planSHA256'),('成片.srt','srtSHA256'),('口播稿.md','scriptSHA256'),('成片.mp4','filmSHA256')]:
        if proof[key]!=digest(old/filename):raise ValueError('原成片备份验收哈希不一致：'+filename)
    if qa['filmSHA256']!=proof['filmSHA256'] or qa.get('humanListening') is not False:raise ValueError('原机器复核记录不匹配')
    if any(x.get('similarity',0)<.8 or x.get('missingNumberTokens') for x in asr_report['lines']):raise ValueError('原语音自动识别未通过')
    return timing

def verified_still_layout(ep):
 # Only the layout generator's single, deterministic GSAP fromTo timeline.
 try:
  page=(ep/'film/index.html').read_text(encoding='utf8')
  if re.search(r'<\s*(?:video|audio|canvas|iframe|object|embed|svg|picture|source|link)\b|@keyframes|@import|\banimation\s*:|\bsrcset\s*=',page,re.I):return False
  scripts=re.findall(r'<script\b([^>]*)>(.*?)</script\s*>',page,re.I|re.S)
  if len(scripts)!=2 or scripts[0][0].strip()!='src="assets/gsap.min.js"' or scripts[0][1].strip():return False
  animation=r'tl\.fromTo\("#shot\d+ [^"\\]+",\{y:26,opacity:\.4\},\{y:0,opacity:1,stagger:\.16,duration:\.48,ease:"power2\.out"\},\d+\.\d+\);'
  if not re.fullmatch(r'const tl=gsap\.timeline\(\{paused:true\}\);(?:'+animation+r')+window\.__timelines=\{main:tl\};',scripts[1][1].strip()):return False
  gsap=ep/'film/assets/gsap.min.js'
  if scripts[1][0].strip() or not gsap.is_file() or digest(gsap)!='92bb9a96476f983d212a2bc4f54c889039c1696dd4461d40a736860938570fbb':return False
  if any(not re.fullmatch(r'["\']?assets/[\w.-]+\.(?:otf|ttf|woff2?)["\']?',u.strip(),re.I) for u in re.findall(r'url\(([^)]*)\)',page,re.I)):return False
  from html.parser import HTMLParser
  from PIL import Image
  class Images(HTMLParser):
   def __init__(self):super().__init__();self.paths=[];self.bad=False
   def handle_starttag(self,tag,attrs):
    attrs=dict(attrs)
    if tag=='img':
     src=attrs.get('src','')
     if not re.fullmatch(r'assets/[\w.-]+\.(?:png|jpe?g|webp)',src,re.I):self.bad=True
     else:self.paths.append(src)
  parser=Images();parser.feed(page)
  if parser.bad:return False
  for name in parser.paths:
   with Image.open(ep/'film'/name) as img:
    if getattr(img,'n_frames',1)!=1:return False
    img.verify()
  return True
 except (OSError,UnicodeError,ValueError):return False

@contextmanager
def still_render_slot():
 # One Chrome/FFmpeg screenshot job at a time across all workers and legacy runs.
 import ctypes
 class Memory(ctypes.Structure):
  _fields_=[('length',ctypes.c_ulong),('load',ctypes.c_ulong),('total',ctypes.c_ulonglong),('available',ctypes.c_ulonglong),('total_page',ctypes.c_ulonglong),('avail_page',ctypes.c_ulonglong),('total_virtual',ctypes.c_ulonglong),('avail_virtual',ctypes.c_ulonglong),('avail_extended',ctypes.c_ulonglong)]
 p=ROOT/'production-feed/still-render.lock';p.parent.mkdir(exist_ok=True)
 with p.open('a+b') as f:
  if f.tell()==0:f.write(b'0');f.flush()
  deadline=time.monotonic()+1200
  while True:
   mem=Memory();mem.length=ctypes.sizeof(mem)
   if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)) and mem.available>=4*1024**3:
    try:f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1);break
    except OSError:pass
   if time.monotonic()>deadline:raise ValueError('静态画面工位或内存暂不可用，可重试')
   time.sleep(3)
  try:yield
  finally:f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)

def render_picture(ep,reuse_confirmed_fallback=False,allow_direct_still=True):
 # Reuse the pinned CLI and upstream user render lock; isolate per-project temp.
 from setup_workspace import env as runtime_env
 runenv=runtime_env();tmp=ep/'worker-render-tmp';tmp.mkdir(exist_ok=True)
 runenv.update(TEMP=str(tmp),TMP=str(tmp),HYPERFRAMES_FFMPEG_PATH=str(WECHAT/'work/hyperframes-tools/ffmpeg/bin/ffmpeg.exe'),HYPERFRAMES_FFPROBE_PATH=str(WECHAT/'work/hyperframes-tools/ffmpeg/bin/ffprobe.exe'))
 node=WECHAT/'_kit/runtime/node/bin/node.exe';cli=WECHAT/'work/hyperframes-tools/runtime/node_modules/hyperframes/bin/hyperframes.mjs';out=ep/'picture.mp4';errors=[];zero_failures=[]
 attempts=((1,['--no-browser-gpu']),(2,[])) if os.environ.get('WW_HF_SOFTWARE_FIRST')=='1' else ((2,['--gpu'] if os.environ.get('WW_VIDEO_NVENC')=='1' else []),(1,['--no-browser-gpu']))
 direct_still=allow_direct_still and verified_still_layout(ep)
 if direct_still:
  errors=['匹配已验证的本地静态图片及确定性 GSAP 组合'];attempts=()
 if reuse_confirmed_fallback:
  try:
   prior=read(ep/'worker-render-fallback.json');old=read(ep/'视觉修订备份'/'plan.json');current=read(ep/'plan.json')
   old_media=[x.get('media') for x in old['scenes'] if x.get('media')];new_media=[x.get('media') for x in current['scenes'] if x.get('media')]
   logs=[ep/'worker-render-attempt-1.log',ep/'worker-render-attempt-2.log']
   same_assets=old_media==new_media and all(Path(x).suffix.lower() in ('.jpg','.jpeg','.png','.webp') for x in new_media)
   confirmed=(same_assets and len(prior.get('trigger',[]))==2 and all('stalled=True' in x for x in prior['trigger']) and all(p.is_file() and 'watchdog stopped zero-progress' in p.read_text(encoding='utf8',errors='replace') for p in logs))
   if confirmed:errors=['复用同项目同静态素材的两次已记录零帧证据'];zero_failures=[True,True];attempts=()
  except (OSError,ValueError,TypeError,KeyError):pass
 for attempt,(workers,extra) in enumerate(attempts,1):
  if out.exists():out.unlink() # regenerable intermediate, never final MP4
  logpath=ep/f'worker-render-attempt-{attempt}.log';attempt_start=time.monotonic();first_start=None;stalled=False;progressed=False
  args=[str(node),str(cli),'render',str(ep/'film'),'--quality','delivery','--sdr','--workers',str(workers),*extra,'-o',str(out)]
  with logpath.open('wb',buffering=0) as output:
   proc=subprocess.Popen(args,env=runenv,stdin=subprocess.DEVNULL,stdout=output,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
   while proc.poll() is None:
    time.sleep(3)
    try:tail=logpath.read_text(encoding='utf8',errors='replace')[-25000:]
    except OSError:tail=''
    if ('Starting browsers' in tail or 'Starting frame capture' in tail or '"code":"start_browsers"' in tail) and first_start is None:first_start=time.monotonic()
    progressed=bool(re.search(r'Capturing frame\s+[1-9]|"framesCompleted"\s*:\s*[1-9]',tail))
    if first_start is not None and not progressed and time.monotonic()-first_start>90:stalled=True;break
    if time.monotonic()-attempt_start>1200:stalled=True;break
   if stalled:
    # Stop only this project's owned Node tree; never touch another render.
    subprocess.run(['taskkill.exe','/PID',str(proc.pid),'/T','/F'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:proc.wait(timeout=10)
    except subprocess.TimeoutExpired:proc.kill();proc.wait()
    output.write(b'\nWorker watchdog stopped zero-progress or timed-out render.\n')
   rc=proc.wait()
  if not stalled and rc==0 and out.is_file() and out.stat().st_size>0:
   shutil.rmtree(tmp,ignore_errors=True)
   return out
  errors.append(f'workers={workers}, rc={rc}, stalled={stalled}, log={logpath}')
  zero_failures.append(stalled and first_start is not None and not progressed)
 # Only documented repeated browser zero-frame stalls permit this narrowly
 # scoped local, still-only renderer. It validates DOM, time and every frame.
 if direct_still or (len(zero_failures)==2 and all(zero_failures)):
  helper=ROOT/'tools/offline_stills_render.cjs';fallback_log=ep/'worker-render-still-fallback.log'
  if out.exists():out.unlink()
  try:
   with still_render_slot(), fallback_log.open('wb') as log:
    completed=subprocess.run([str(node),str(helper),str(ep),str(out)],env=runenv,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=log,check=True,timeout=1200)
   report=json.loads(completed.stdout.decode('utf8').strip().splitlines()[-1]);tim=read(ep/'timing.json');expected=round(float(tim['duration'])*30)
   probe=WECHAT/'work/hyperframes-tools/ffmpeg/bin/ffprobe.exe'
   meta=json.loads(subprocess.check_output([str(probe),'-v','error','-select_streams','v:0','-show_entries','stream=width,height,pix_fmt,color_range,avg_frame_rate,nb_frames:format=duration','-of','json',str(out)]))
   stream=meta['streams'][0]
   if (report.get('frames')!=expected or report.get('expected_frames')!=expected or
       len(report.get('scene_frames',[]))!=len(tim['scenes']) or not all(report['scene_frames']) or
       int(stream['width'])!=1080 or int(stream['height'])!=1920 or stream['pix_fmt']!='yuv420p' or
       stream.get('color_range')!='tv' or stream['avg_frame_rate']!='30/1' or
       int(stream.get('nb_frames',0))!=expected or abs(float(meta['format']['duration'])-float(tim['duration']))>.09):
    raise ValueError('逐帧后备输出的场景、帧数、色域或时间轴不一致')
   write(ep/'worker-render-fallback.json',{'method':'本机 Puppeteer/Chrome 静态图片逐帧，FFmpeg全范围转有限范围','trigger':errors,'report':report,'probe':meta,'pictureSHA256':digest(out),'humanReview':False})
   shutil.rmtree(tmp,ignore_errors=True)
   return out
  except (OSError,ValueError,KeyError,IndexError,TypeError,subprocess.SubprocessError) as e:
   errors.append('静态图片后备失败：'+str(e)+'；日志 '+str(fallback_log))
   if direct_still:
    return render_picture(ep,reuse_confirmed_fallback=False,allow_direct_still=False)
 shutil.rmtree(tmp,ignore_errors=True)
 raise ValueError('HyperFrames 渲染失败，已用双/单Chrome尝试：'+'; '.join(errors))

def rerender_visual(ep,item):
    preflight(ep,item)
    verify_reused_voice(ep,item)
    sys.path.insert(0,str(MATRIX))
    import workbench
    workbench.render_single(ep)
    style=ep/'visual.css'
    if not proof_ok(ep,item):raise ValueError('新成片和验收哈希不一致')
    visual_record(ep,item)
    oldqa=read(ep/'视觉修订备份'/'批量机器核验.json');oldqa.update(filmSHA256=digest(ep/'成片.mp4'),sourceSHA256=digest(item['body_path']),humanListening=False,status='已生成，机器核验；人工试听待',visualStyleSHA256=digest(style) if style.is_file() else None,note='口播逐句未变，复用原旁白及其既有自动识别；图轨和技术验收重新生成')
    write(ep/'批量机器核验.json',oldqa);compact(ep,item)

def restore_cached_dry(ep):
    """Restore only byte-identical retained takes so the official recorder can retake changed lines."""
    sys.path.insert(0,str(SCOPE));from voice_profile import voice_directory
    drydir=voice_directory(ep)
    try:manifest=read(drydir/'voice-manifest.json')
    except (OSError,ValueError,TypeError):return 0
    restored=0
    for i,take in enumerate(manifest.get('takes',[]),1):
        try:
            dst=drydir/f'line_{i}.wav';src=ep/'takes'/f'{i:02d}.wav';meta=read(src.with_suffix('.json'));drymeta=read(drydir/f'line_{i}.take.json')
            if dst.exists():continue
            if meta.get('text')!=take['text'] or drymeta.get('text')!=take['text'] or meta.get('sha256')!=take['audioSHA256'] or drymeta.get('audioSHA256')!=take['audioSHA256'] or digest(src)!=take['audioSHA256']:continue
            shutil.copyfile(src,dst);restored+=1
        except (OSError,ValueError,TypeError,KeyError):continue
    return restored

def verified_cached_takes(ep,plan):
    """Allow interrupted renders to reuse complete hash-checked individual takes."""
    try:
        sys.path.insert(0,str(SCOPE));from voice_profile import voice_directory
        drydir=voice_directory(ep)
        manifest=read(drydir/'voice-manifest.json');lines=[line for sc in plan['scenes'] for line in sc['lines']]
        sys.path.insert(0,str(SCOPE));from voice_profile import signature
        if manifest.get('provider')!='cosyvoice-cli' or manifest.get('signature')!=signature(ep=ep):return False
        if [x['text'] for x in manifest['takes']]!=lines:return False
        for i,take in enumerate(manifest['takes'],1):
            dry=drydir/f'line_{i}.wav';rendered=ep/'takes'/f'{i:02d}.wav';meta=read(rendered.with_suffix('.json'))
            if meta.get('text')!=lines[i-1] or meta.get('sha256')!=take['audioSHA256'] or (dry.exists() and digest(dry)!=take['audioSHA256']) or digest(rendered)!=take['audioSHA256']:return False
        return True
    except (OSError,ValueError,TypeError,KeyError):return False

def _render_unlocked(ep,item):
 preflight(ep,item)
 if shutil.disk_usage(ep).free < 2*1024**3:raise ValueError('磁盘可用空间不足 2 GiB，保留工程等待清理')
 # Matrix's verified routine reuses VoiceStudio 1x, layout, shared material checks,
 # timing, captions, finishing and hash proof; it does not hand off on its own.
 sys.path.insert(0,str(MATRIX));import workbench
 original_run=workbench.run
 def run_with_local_style(args,**kwargs):
  names=[Path(str(arg)).name for arg in args]
  if 'audio.py' in names and 'record' in [str(x) for x in args]:
   if verified_cached_takes(ep,read(ep/'plan.json')):
    print('录音缓存逐句及哈希匹配，继续使用已有录音。',flush=True);return None
   restored=restore_cached_dry(ep)
   if restored:print(f'已从哈希一致的逐句录音恢复 {restored} 条干声，交给原录音器检查并仅补录变化句。',flush=True)
  if globals().get('worker_progress'):
   phase='voice_wait_or_record' if 'audio.py' in names and 'record' in [str(x) for x in args] else ('visual_render' if 'hyperframes.ps1' in names else 'local_pipeline')
   worker_progress(phase)
  if 'hyperframes.ps1' in names:result=render_picture(ep)
  else:result=original_run(args,**kwargs)
  if 'audio.py' in names and 'record' in [str(x) for x in args] and globals().get('worker_voice_release'):
   worker_voice_release()
  return result
 workbench.run=run_with_local_style
 try:workbench.render_single(ep)
 finally:workbench.run=original_run
 if not proof_ok(ep,item):raise ValueError('成片和验收哈希不一致')
 asr(ep)
 visual_record(ep,item)
 write(ep/'批量机器核验.json',{'filmSHA256':digest(ep/'成片.mp4'),'sourceSHA256':digest(item['body_path']),'status':'已生成，机器核验；人工试听待','humanListening':False,'visualStyleSHA256':digest(ep/'visual.css') if (ep/'visual.css').exists() else None})
 compact(ep,item)

def render(ep,item):
 with episode_lock(ep):return _render_unlocked(ep,item)

def main():
 p=argparse.ArgumentParser();p.add_argument('action',choices=('status','prepare','extract','draft','run','visual-record','visual-backup','visual-rerender'));p.add_argument('--count',type=int,default=1);p.add_argument('--id');a=p.parse_args()
 if a.count<1:raise ValueError('--count 须为正整数')
 with nullcontext():
  items,issues=snapshot();report={'issues':issues,'counts':{},'items':[]}
  for x in items:report['counts'][x['state']]=report['counts'].get(x['state'],0)+1
  if a.action=='status':
   report['items']=[{k:x[k] for k in ('position_hint','id','title','date','state')} for x in items if x['state'] not in ('已有成片','本批已生成')][:30]
   report['ready_with_body']=[{k:x[k] for k in ('position_hint','id','title','date','state')} for x in items if x['state'] in ('待编稿和选材','待事实与素材依据','待预检','待自动复核')]
   print(json.dumps(report,ensure_ascii=False,indent=2));return
  if a.action=='visual-backup':
   chosen=[x for x in items if (not a.id or x['id']==a.id) and x['state'] in ('本批已生成','待预检','待自动复核')][:a.count]
   for x in chosen:
    with episode_lock(Path(x['project'])):report['items'].append({'id':x['id'],'backup':str(backup_visual(Path(x['project']),x['source']))})
   print(json.dumps(report,ensure_ascii=False,indent=2));return
  if a.action=='visual-rerender':
   chosen=[x for x in items if (not a.id or x['id']==a.id) and x['state'] in ('待预检','待自动复核')][:a.count]
   for x in chosen:
    ep=Path(x['project'])
    try:
     with episode_lock(ep):rerender_visual(ep,x['source'])
     state='视觉续渲完成，机器核验；人工试听待'
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as e:state='视觉续渲未完成：'+str(e)
    report['items'].append({'id':x['id'],'state':state,'project':str(ep)})
   write(STATE,report);print(json.dumps(report,ensure_ascii=False,indent=2));return
  if a.action=='visual-record':
   chosen=[x for x in items if (not a.id or x['id']==a.id) and x['state']=='本批已生成'][:a.count]
   for x in chosen:
    with episode_lock(Path(x['project'])):report['items'].append({'id':x['id'],'visual':visual_record(Path(x['project']),x['source'])})
   print(json.dumps(report,ensure_ascii=False,indent=2));return
  candidates=[x for x in items if (not a.id or x['id']==a.id) and x['state'] in ('待编稿和选材','待事实与素材依据','待预检','待自动复核')]
  done=0
  for x in candidates:
   ep=Path(x['project']);ep.mkdir(parents=True,exist_ok=True)
   if not (ep/'article.json').exists():write(ep/'article.json',{k:v for k,v in x['source'].items() if k!='episode_dir'})
   if a.action=='prepare':
    report['items'].append({'id':x['id'],'state':x['state'],'project':str(ep)});done+=1
   elif a.action=='extract':
    count=extract_paragraphs(ep,x['source']);report['items'].append({'id':x['id'],'state':f'已建立 {count} 段原文索引，待核','project':str(ep)});done+=1
   elif a.action=='draft' and x['state']=='待编稿和选材':
    try:draft(ep,x['source']);state='已生成模型草稿，待核事实和选材';done+=1
    except (ValueError,OSError,KeyError,TypeError,subprocess.SubprocessError) as e:
     state=str(e) if str(e).startswith('待处理：') else '草稿未完成：'+str(e)
    report['items'].append({'id':x['id'],'state':state,'project':str(ep)});write(STATE,report)
   elif a.action=='run' and x['state'] in ('待预检','待自动复核'):
    try:
     if x['state']=='待自动复核':
      preflight(ep,x['source']);asr(ep);visual_record(ep,x['source']);write(ep/'批量机器核验.json',{'filmSHA256':digest(ep/'成片.mp4'),'sourceSHA256':digest(x['source']['body_path']),'status':'已生成，机器核验；人工试听待','humanListening':False,'visualStyleSHA256':digest(ep/'visual.css') if (ep/'visual.css').exists() else None});compact(ep,x['source'])
     else:render(ep,x['source'])
     state='已生成，机器核验；人工试听待';done+=1
    except (ValueError,OSError,KeyError,TypeError,subprocess.SubprocessError) as e:state='未完成：'+str(e)
    report['items'].append({'id':x['id'],'state':state,'project':str(ep)});write(STATE,report)
   else:report['items'].append({'id':x['id'],'state':x['state'],'project':str(ep)})
   if done>=a.count:break
  write(STATE,report);print(json.dumps(report,ensure_ascii=False,indent=2))
if __name__=='__main__':
 try:main()
 except (OSError,ValueError,KeyError,TypeError) as e:print('批次未推进：'+str(e),file=sys.stderr);sys.exit(1)
