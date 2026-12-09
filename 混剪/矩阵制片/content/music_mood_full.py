"""Measure CLAP mood similarity over every 10s window; incremental by source SHA."""
from runtime_paths import path as runtime_path
import json,os,sys,types,hashlib
from pathlib import Path
import numpy as np
from transformers import ClapFeatureExtractor
from runtime_root import runtime_root
ROOT=Path(str(runtime_path('workspace')));LIB=Path(os.environ.get('MIXCUT_MUSIC_ROOT',str(runtime_path('bgm'))))
OUT=runtime_root()/'内容生产数据/配乐库/全曲情绪分析.json'
sys.path.insert(0,str(ROOT/'WHFactory/project/work/wanwuhui_1125/promo'))
sys.modules['factory_locations']=types.SimpleNamespace(BUNDLE=ROOT/'WHFactory')
import audition
audition.PROMPTS={'calm':['Calm gentle warm acoustic instrumental music, soft and relaxing.'], 'focused':['Neutral steady focused instrumental music for a professional explanatory presentation.'], 'active':['Bright uplifting active rhythmic instrumental music for a product promotion.'], 'tense':['Dark tense suspenseful instrumental music with ominous atmosphere.']}
def main():
 OUT.parent.mkdir(parents=True,exist_ok=True)
 try: old=json.loads(OUT.read_text('utf8'))
 except (OSError,ValueError):old={}
 rows={r['sha256']:r for r in old.get('tracks',[])}
 refs=audition.text_vectors(); net=audition.session(audition.MODELS/'onnx/audio_model_quantized.onnx',3); proc=ClapFeatureExtractor.from_pretrained(str(audition.MODELS),local_files_only=True)
 for p in sorted(LIB.iterdir()):
  if p.suffix.lower() not in ('.mp3','.m4a'):continue
  sha=hashlib.sha256(p.read_bytes()).hexdigest()
  if sha in rows:continue
  y=audition.archive_audio(p);windows=[]
  for pos in range(0,len(y),480000):
   clip=y[pos:pos+480000]
   if len(clip)<24000:continue
   features=proc(clip,sampling_rate=48000,return_tensors='np')['input_features'].astype('float32')
   vec=audition.unit(net.run(None,{'input_features':features})[0])[0]
   scores={k:round(float(np.mean(v@vec))*100,3) for k,v in refs.items()}
   windows.append({'start_seconds':pos/48000,'end_seconds':(pos+len(clip))/48000,'scores':scores})
  if not windows:raise ValueError(f'无法分析：{p}')
  means={k:round(sum(w['scores'][k] for w in windows)/len(windows),3) for k in refs}
  ranked=sorted(means,key=means.get,reverse=True)
  rows[sha]={'file':str(p),'sha256':sha,'scores':means,'ranked':ranked,'margin':round(means[ranked[0]]-means[ranked[1]],3),'windows':windows,'method':'CLAP 相似度：全曲连续十秒窗，不是情绪概率'}
  tmp=OUT.with_suffix('.tmp');tmp.write_text(json.dumps({'tracks':list(rows.values())},ensure_ascii=False,indent=2),encoding='utf8');os.replace(tmp,OUT)
  print(p.name,means,flush=True)
if __name__=='__main__':main()
