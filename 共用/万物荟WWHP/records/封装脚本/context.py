from gather import *
import base64, hashlib, re, mimetypes, collections
from datetime import datetime,timezone
mem=P/'.codex/memories_v2'
ctx=KIT/'context';ctx.mkdir(exist_ok=True)
notes=mem/'extensions/ad_hoc/notes'
for f in notes.glob('*.md'):
 if 'wechat-series' not in f.name and 'wechat-video-' not in f.name and 'wechat-yangping' not in f.name:
  take((f,'memory/notes/'+f.name))
for f in (mem/'rollout_summaries').glob('*.md'):
 if any(k in f.name for k in ('te cw'.replace(' ',''),'Hh8k','HtIg','lv6o','06dK','6WjR','Zh11')):
  take((f,'memory/rollout_summaries/'+f.name))
sources={'01a20c7a':'01-文案与开场主对话','01a20691':'02-工厂混剪和配音主对话','01a20cec':'03-豆包提示词规则','01a20c84':'04-开场素材交付','01a20ce8':'05-早期配音修订','01a2157f':'06-语速复核','01a215d6':'07-真真音色试听','01a216cd':'08-工厂分支记录','01a21715':'09-工厂分支记录','01a21737':'10-工厂分支记录'}
folder=ctx/'attachments';folder.mkdir(exist_ok=True)
assets=[];missing=[];index=[]; finaltexts=[]
def save_image(url):
 if not isinstance(url,str) or not url.startswith('data:') or ';base64,' not in url:return None
 prefix,body=url.split(',',1)
 content=base64.b64decode(body); extension=mimetypes.guess_extension(prefix[5:].split(';')[0]) or '.bin'
 name=hashlib.sha256(content).hexdigest()[:24]+extension
 file=folder/name
 if not file.exists():file.write_bytes(content)
 return 'attachments/'+name
def sanitize(text):
 # Ordinary messages may quote temporary CDN signatures. Keep the link's address, strip its ticket.
 text=re.sub(r'(?i)([?&](?:X-Amz-Signature|X-Amz-Security-Token|access_token|refresh_token|session_token|x-oss-signature|auth_key|x-signature)=)[^&#\s)]+',r'\1[已省略会话票据]',text)
 return text
def link_input(original):
 src=Path(original.replace('/','\\'))
 if not src.is_file():return
 if src.is_relative_to(F) or src.is_relative_to(MAIN) or src.is_relative_to(Path('E:/素材共享')):return
 if not (src.is_relative_to(MSG) or src.is_relative_to(P/'Desktop') or src.is_relative_to(LOCAL/'Temp')): return
 if src.suffix.lower() not in {'.png','.jpg','.jpeg','.webp','.mp4','.mov','.m4a','.mp3','.wav','.md','.txt','.pdf','.ppt','.pptx','.zip'}:return
 for root in [KIT/'inputs/originals',KIT/'inputs/voice',KIT/'inputs',KIT/'voices',KIT/'.agents/skills/rewrite-wanwuhui-videos']:
  dst=root/src.name
  if dst.is_file() and dst.stat().st_size==src.stat().st_size:
   assets.append([str(src),dst.relative_to(KIT).as_posix()]);return
 name=src.name;dest=KIT/'inputs/conversation'/name
 if dest.is_file() and dest.stat().st_size!=src.stat().st_size:dest=dest.with_name(hashlib.sha256(str(src).encode()).hexdigest()[:8]+'-'+name)
 if not dest.exists():take((src,dest.relative_to(KIT).as_posix()))
 assets.append([str(src),dest.relative_to(KIT).as_posix()])
for tag,title in sources.items():
 paths=list((P/'.codex/sessions').rglob('*'+tag+'*.jsonl'))
 if not paths: continue
 src=paths[0]; public=[]
 with src.open(encoding='utf8') as log:
  for raw in log:
   try: j=json.loads(raw)
   except ValueError:continue
   y=j.get('payload',{})
   if j.get('type')!='response_item' or y.get('type')!='message' or y.get('role') not in ('user','assistant'):continue
   role=y['role']
   if role=='assistant' and y.get('phase') not in ('commentary','final_answer',None):continue
   parts=[]
   for a in y.get('content',[]):
    t=a.get('type','')
    if t in ('input_text','output_text','text'):
     value=a.get('text','').strip()
     if value.startswith(('<environment_context>','# AGENTS.md instructions','<subagent_notification','<developer_message','<turn_aborted>')):continue
     if role=='user' and ('# Files mentioned by the user:' in value or 'path="' in value):
      for old in re.findall(r'(?:## [^\r\n]+?:\s*|path=")([a-zA-Z]:[\\/][^\r\n"<>]+?)(?="\s*[/ >]|\r?$)',value,re.M):link_input(old.strip())
     if value:parts.append({'text':sanitize(value)})
    elif t in ('input_image','output_image','image','audio','input_audio','output_audio'):
     url=a.get('image_url') or a.get('url') or a.get('data')
     if isinstance(url,dict):url=url.get('url')
     ref=save_image(url)
     if ref:parts.append({'attachment':ref})
   if parts:
    public.append(dict(timestamp=j.get('timestamp'),role=role,phase=y.get('phase'),parts=parts))
    if role=='assistant' and tag=='01a20c7a' and y.get('phase')=='final_answer':
     text='\n'.join(p.get('text','') for p in parts)
     if re.search(r'07[｜｜ ·]|10[｜｜ ·]',text):finaltexts.append(text)
    if tag=='01a20c7a' and role=='user' and any('把我这个项目打包内容要全部' in a.get('text','') for a in parts):break
 records=ctx/(title+'.jsonl')
 with records.open('w',encoding='utf8') as out:
  for row in public:out.write(json.dumps(row,ensure_ascii=False)+'\n')
 parts=['# '+title,'','原工作线程 '+src.stem[-36:],'']
 for r in public:
  parts+=['## '+('用户' if r['role']=='user' else '助手')+' · '+str(r['timestamp']),'']
  parts+=[v['text'] if 'text' in v else f"![对话附件]({v['attachment']})" for v in r['parts']];parts+=['']
 (ctx/(title+'.md')).write_text('\n'.join(parts),'utf-8-sig')
 index.append(dict(title=title,thread=src.stem[-36:],messages=len(public),user=sum(r['role']=='user' for r in public),last=public[-1]['timestamp'] if public else None))
(ctx/'INDEX.json').write_text(json.dumps(index,ensure_ascii=False,indent=2),'utf8')
(ctx/'附件路径对照.json').write_text(json.dumps(sorted(set(tuple(x) for x in assets)),ensure_ascii=False,indent=2),'utf8')
out=KIT/'copybook';out.mkdir(exist_ok=True)
for name in ['万物荟_三条混剪口播.txt','万物荟_04-06纯口播.txt']:shutil.copy2(MAIN/'outputs/工厂混剪文案'/name,out/name)
for label,prefix in [('07-09','07'),('10-12','10')]:
 candidates=[t for t in finaltexts if re.search(r'(^|\n)\s*(?:#{1,4}\s*|\*\*)?'+prefix+r'\s*[｜|·]',t)]
 if candidates:(out/('万物荟_'+label+'纯口播.md')).write_text(candidates[-1],'utf-8-sig')
 else:
  path=F/('work/wanwuhui_1125/new/'+label+'口播.json')
  data=json.loads(path.read_text('utf8'))
  (out/('万物荟_'+label+'纯口播.md')).write_text('\n\n'.join('## '+n+'｜'+v['name']+'\n\n'+'\n\n'.join(''.join(b) for b in v['blocks']) for n,v in data.items()),'utf-8-sig')
print(index,flush=True);print('attachments',len(list(folder.iterdir())),len(assets))
