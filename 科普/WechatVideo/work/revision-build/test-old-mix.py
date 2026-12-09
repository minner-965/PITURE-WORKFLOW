from pathlib import Path
import subprocess
import numpy as np
from scipy import signal
base=Path.cwd()
ffmpeg=base/'work/hyperframes-tools/ffmpeg/bin/ffmpeg.exe'
def read(path):
    return np.frombuffer(subprocess.check_output([str(ffmpeg),'-v','error','-i',str(path),'-vn','-ar','16000','-ac','1','-f','f32le','-']),dtype='<f4')
track=read(next((base/'outputs').glob('*.mp4')))
voice=read(base/'work/wx-video/assets/voiceover.wav')
bgm=read(base/'work/wx-video/assets/bgm.wav')
corr=signal.correlate(track[:64000],voice[:64000],mode='full',method='fft')
lag=int(np.argmax(corr)-63999)
off1=max(lag,0);off2=max(-lag,0); size=min(len(track)-off1,len(voice)-off2,len(bgm)-off2)
y=track[off1:off1+size]
X=np.stack([voice[off2:off2+size],bgm[off2:off2+size]],axis=-1)
gains=np.linalg.lstsq(X,y,rcond=None)[0]; rms=lambda x:20*np.log10(np.sqrt(np.mean(x*x))+1e-12)
print('lag',lag,'gains',gains,'voice rms',rms(X[:,0]*gains[0]),'music rms',rms(X[:,1]*gains[1]),'residual',rms(X@gains-y))
