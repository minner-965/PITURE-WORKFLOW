"""Whole-track HDemucs inference; 10s overlapping windows with weighted stitching."""
from runtime_paths import path as runtime_path
import hashlib,json,os,subprocess,traceback
from pathlib import Path
import numpy as np
import torch,torchaudio
from scipy.io import wavfile
from runtime_root import runtime_root
ROOT=Path(str(runtime_path('workspace'))); LIB=Path(os.environ.get('MIXCUT_MUSIC_ROOT',str(runtime_path('bgm')))); OUT=runtime_root()/'内容生产数据'/'配乐库'/'全曲分轨';OUT.mkdir(parents=True,exist_ok=True)
os.environ.setdefault('TORCH_HOME',str(runtime_root()/'models'/'torch'))
FF=ROOT/'矩阵制片/程序/MixCut/bin/ffmpeg.exe'
torch.set_num_threads(6)
bundle=torchaudio.pipelines.HDEMUCS_HIGH_MUSDB_PLUS
model=bundle.get_model().eval()
for p in sorted(LIB.iterdir()):
 if p.suffix.lower() not in ('.mp3','.m4a'):continue
 sha=hashlib.sha256(p.read_bytes()).hexdigest();dest=OUT/sha;dest.mkdir(exist_ok=True)
 if (dest/'done.json').exists():continue
 try:
  raw=subprocess.check_output([str(FF),'-v','error','-i',str(p),'-ac','2','-ar','44100','-f','f32le','-'])
  x=np.frombuffer(raw,'<f4').copy().reshape(-1,2).T
  if not np.isfinite(x).all():raise ValueError('原曲含非有限样本')
  mono=x.mean(axis=0);mean=float(mono.mean());std=float(mono.std())
  if std<1e-7:raise ValueError('原曲接近静音')
  x=(x-mean)/std; n=x.shape[1]; chunk=441000; hop=220500
  accum=np.zeros((4,2,n),np.float32); weights=np.zeros(n,np.float32)
  with torch.inference_mode():
   for start in range(0,n,hop):
    end=min(n,start+chunk); length=end-start
    batch=torch.from_numpy(x[:,start:end]).unsqueeze(0)
    if length<chunk:batch=torch.nn.functional.pad(batch,(0,chunk-length))
    prediction=model(batch)[0,:,:,:length].cpu().numpy()*std+mean/4
    if not np.isfinite(prediction).all():raise ValueError(f'模型输出非有限样本 {start/44100:.1f}s')
    ramp=min(hop,length//2);w=np.ones(length,np.float32)
    if start>0 and ramp:w[:ramp]=np.linspace(0,1,ramp,dtype=np.float32)
    if end<n and ramp:w[-ramp:]=np.minimum(w[-ramp:],np.linspace(1,0,ramp,dtype=np.float32))
    accum[:,:,start:end]+=prediction*w;weights[start:end]+=w
    print(p.name,round(end/n*100,1),flush=True)
  if np.min(weights)<=0:raise ValueError('分轨拼接存在未覆盖样本')
  accum/=weights
  original=x*std+mean; reconstructed=accum.sum(axis=0)
  error=float(np.sqrt(np.mean((original-reconstructed)**2))/max(np.sqrt(np.mean(original**2)),1e-9))
  if not np.isfinite(error) or error>1.0:raise ValueError(f'分轨重构误差过大 {error}')
  wavfile.write(dest/'target_3_vocals.wav',44100,accum[3].T)
  (dest/'done.json').write_text(json.dumps({'source':str(p),'sha256':sha,'separator':'torchaudio 2.10.0 HDEMUCS_HIGH_MUSDB_PLUS','finite':True,'reconstruction_rms_error_ratio':error},ensure_ascii=False,indent=2),encoding='utf8')
  if os.environ.get('MIXCUT_SEPARATOR_FIRST_ONLY')=='1':break
 except Exception:
  (dest/'error.txt').write_text(traceback.format_exc(),encoding='utf8')
