from gather import *
import json,re,hashlib,shutil,collections
def save(p,d):
 p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(d,ensure_ascii=False,indent=2),'utf-8-sig')
kit=KIT; src=F/'work/wanwuhui_1125';k=kit/'example'
scr=json.loads((src/'new/10-12口播.json').read_text('utf8'))['10']
recipe=json.loads((src/'new/10-12镜头.json').read_text('utf8'))['10'];recipe.pop('illustrations',None)
save(k/'新片结构示例.json',dict(code='13',script=scr,recipe=recipe,title_lines=['报价单上','那两个字'],accent_word='两个字',title_end_cue=2))
(k/'试听.txt').write_text('都写五百毫克，怎么差了一半？','utf-8-sig')
# Preserve saved original clips and tools used by the opening-export project; signed delivery URLs in source are transient.
for f in (SHE/'work').glob('*'):
 if f.is_file() and f.suffix.lower() in ('.mp4','.mov','.png','.jpg','.jpeg'):
  take((f,'history/opening-export/'+f.name))
for name in ['latest-doubao-timestamps.cjs','find-doubao-media.cjs']:
 f=SHE/'work'/name
 if f.exists():take((f,'history/opening-export/'+name))
# Match old chat attachment paths with actual stored images and documents.
errors=[];aliases=[]; ctx=KIT/'context'
for doc in ctx.glob('*.jsonl'):
 for line in doc.read_text('utf8').splitlines():
  msg=json.loads(line)
  if msg['role']!='user': continue
  media=[r['attachment'] for r in msg['parts'] if 'attachment' in r]
  lines='\n'.join(p.get('text','') for p in msg['parts'])
  for name,path in re.findall(r'^## ([^\r\n]+?): ([A-Za-z]:[^\r\n]+)$',lines,re.M):
   path=Path(path.strip())
   if path.exists():
    for root,new in [(Path('E:/素材共享'),KIT/'media'),(SHE/'outputs',KIT/'openings/outputs'),(MAIN,KIT/'project'),(F,KIT/'factory')]:
     if path.is_relative_to(root):aliases.append([str(path),(new/path.relative_to(root)).relative_to(KIT).as_posix()])
   else:
    equivalent=None
    if name=='豆包生成视频.mp4':equivalent='history/opening-export/豆包生成视频.mp4'
    elif media and path.suffix.lower() in ('.png','.jpg','.jpeg'):equivalent='context/'+media[0]
    if equivalent:aliases.append([str(path),equivalent])
    else: errors.append([str(path),'源机附件路径已无文件；历史偏好与现存导出另存。'])
listfile=ctx/'附件路径对照.json'
merged=json.loads(listfile.read_text('utf-8-sig'))+aliases
save(listfile,sorted({tuple(r) for r in merged}))
save(KIT/'records/旧路径与缺件.json',dict(missing_attachments=errors,known=['01、02 的原发布 MP4 未在当前文档、桌面或指定素材库找到；保留文案、原工程和一切仍在的过程文件。','03–12 以 releases.json 的现存 MP4 为准。旧杨平独立录音等历史清理记录见 factory/work/voicestudio/yangping_dual11/approval.json。','豆包分享页最初未能访问。原截图、通用白罐参考图和已下载开场已保留。']))
# Project-scoped extracts of the memory index; full relevant raw notes and summaries are also in memory/.
mem=(P/'.codex/memories_v2/memory_summary.md').read_text('utf-8-sig')
parts=re.split(r'(?m)(?=^### )',mem)
kept=[a for a in parts if a.startswith('### ') and any(k in a.splitlines()[0].lower() for k in ('factory','openings','doubao','narration','混剪','配音','开场'))]
if kept:(KIT/'memory/原索引项目节选.md').write_text('# 项目相关的旧机记忆索引节选\n\n'+'\n'.join(kept),'utf-8-sig')
save(KIT/'records/目录来源.json',dict(snapshot='2026-11-27 Asia/Shanghai',sources={rel:str(p) for p,rel in SOURCES if p.exists()},confirmed_roles={'真真':'5f44ffc0','杨平':'9524645c'},copy_from_chat_through='12'))
print('指南附件索引',len(merged),'失效原路径',errors,flush=True)
