from pathlib import Path
import os,sys,re,json,time
os.environ['PYTHONUTF8']='1'
root=Path(os.environ['TEMP'])/'mixcut-five-original-20261130';root.mkdir(exist_ok=True);os.environ['MIXCUT_CONTENT_DATA']=str(root)
sys.path.insert(0,r'F:/codex/矩阵制片/content')
from contextlib import ExitStack
from render import Speech
from benchmarks import probe
text=Path(r'F:/codex/矩阵制片/内容生产数据/05-爆款素材原创裂变-五条新稿.md').read_text('utf8')
chapters=re.split(r'(?m)^##\s+0[1-5]　',text)[1:]
result=[]
with ExitStack() as stack:
 speech=Speech(stack)
 for i,chapter in enumerate(chapters,1):
  head,body=chapter.split('\n',1); main=body.split('**配画面**')[0]
  paragraphs=[x.strip() for x in main.strip().split('\n\n')][1:]
  result.append({'number':i,'title':head.strip(),'paragraphs':[]})
  for n,line in enumerate(paragraphs,1):
   print(f'开始配音 {i}/5 第 {n}/{len(paragraphs)} 段',flush=True)
   f=speech.record('杨平',line);dur,_=probe(f)
   result[-1]['paragraphs'].append({'text':line,'audio':str(f),'duration':dur})
   (root/'speech.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
   print(f'完成配音 {i}/{5} 第 {n} 段 {dur:.2f}秒',flush=True)
