"""Incremental AudioSet inference on completed separated vocals."""
from runtime_paths import path as runtime_path
import json,os,subprocess
from pathlib import Path
import numpy as np
import onnxruntime as ort
from transformers import ASTFeatureExtractor
from runtime_root import runtime_root
ROOT=Path(str(runtime_path('workspace')));DATA=runtime_root()/'内容生产数据/配乐库';MODELS=runtime_root()/'models/ast-audioset'
OUT=DATA/'AudioSet独立复核.json';FF=ROOT/'矩阵制片/程序/MixCut/bin/ffmpeg.exe'
FOCUS={'Music','Speech','Singing','Male singing','Female singing','Child singing','Choir','Musical instrument','Rapping','Chant','Yodeling'}
def main():
 state=json.loads(OUT.read_text('utf8')) if OUT.is_file() else {'effects':{},'tracks':{}}
 labels=json.loads((MODELS/'config.json').read_text('utf8'))['id2label'];extract=ASTFeatureExtractor.from_pretrained(str(MODELS),local_files_only=True)
 options=ort.SessionOptions();options.intra_op_num_threads=3;options.inter_op_num_threads=1
 net=ort.InferenceSession(str(MODELS/'model_quantized.onnx'),options,providers=['CPUExecutionProvider']); name=net.get_inputs()[0].name
 for done in sorted((DATA/'全曲分轨').glob('*/done.json')):
  sha=done.parent.name
  if sha in state['tracks']:continue
  wav=done.parent/'target_3_vocals.wav';raw=subprocess.check_output([str(FF),'-v','error','-i',str(wav),'-ac','1','-ar','16000','-f','f32le','-']); y=np.frombuffer(raw,'<f4')
  if not np.isfinite(y).all():raise ValueError('分轨包含非有限样本')
  windows=[]
  for pos in range(0,len(y),128000):
   clip=y[pos:pos+160000]
   if len(clip)<8000 and pos:continue
   rms=float(np.sqrt(np.mean(clip.astype('float64')**2))); tags={}
   if rms>1e-5:
    clip=clip/max(.35,float(np.max(np.abs(clip)))/.85)
    features=extract(clip,sampling_rate=16000,return_tensors='np')['input_values'].astype('float32');logits=net.run(None,{name:features})[0][0];probs=1/(1+np.exp(-np.clip(logits,-60,60)))
    tags={label:round(float(probs[int(i)]),5) for i,label in labels.items() if label in FOCUS}
   windows.append({'start':pos/16000,'end':(pos+len(clip))/16000,'rms':rms,'tags':tags})
  state['tracks'][sha]={'file':str(wav),'seconds':len(y)/16000,'windows':windows}
  tmp=OUT.with_suffix('.tmp');tmp.write_text(json.dumps(state,ensure_ascii=False,indent=1),encoding='utf8');os.replace(tmp,OUT)
if __name__=='__main__':main()
