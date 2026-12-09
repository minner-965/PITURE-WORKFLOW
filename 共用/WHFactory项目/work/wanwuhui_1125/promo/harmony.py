"""Estimate stable major harmony and rhythmic energy by local eight-second section."""
from factory_locations import BUNDLE
import json
import os
import subprocess
from pathlib import Path
import numpy as np
from scipy import ndimage,signal

HERE=Path(__file__).resolve().parent
LIB=Path('E:/共享文件夹/素材库/配乐/bgm')
FF=(BUNDLE / 'runtime/MixCut/bin/ffmpeg.exe')
MAJOR=np.array([6.35,2.23,3.48,2.33,4.38,4.09,2.52,5.19,2.39,3.66,2.29,2.88])
MINOR=np.array([6.33,2.68,3.52,5.38,2.60,3.53,2.54,4.75,3.98,2.69,3.34,3.17])
def normalized(x):
    x=x-x.mean(axis=-1,keepdims=True)
    return x/(np.linalg.norm(x,axis=-1,keepdims=True)+1e-8)
keys=normalized(np.stack([np.roll(profile,key) for profile in (MAJOR,MINOR) for key in range(12)]))
chord=np.zeros((24,12))
for n in range(24):
    base=n%12;chord[n,base]=1;chord[n,(base+(4 if n<12 else 3))%12]=.86;chord[n,(base+7)%12]=.76
chord=normalized(chord)
T=['C','Db','D','Eb','E','F','Gb','G','Ab','A','Bb','B']

def extract(path):
    raw=subprocess.check_output([str(FF),'-v','error','-nostdin','-i',str(path),'-t','156','-ac','1','-ar','11025','-f','f32le','-'],stderr=subprocess.DEVNULL)
    y=np.frombuffer(raw,'<f4')
    size=4096;hop=1024
    f,t,z=signal.stft(y,11025,nperseg=size,noverlap=size-hop,boundary=None)
    s=np.abs(z)
    # Use local maxima instead of summing overtone-heavy wide FFT bands.
    peak=(s==ndimage.maximum_filter1d(s,size=7,axis=0)) & (s>.00017)
    midi=69+12*np.log2(np.maximum(f,1)/440)
    tone=np.rint(midi).astype(int)
    w=np.exp(-.5*((midi-tone)/.29)**2)
    keep=(f>=60)&(f<=2500)
    clipped=np.maximum(0,s)*peak*w[:,None]*keep[:,None]
    chrom=np.stack([(clipped[tone%12==k]**.80).sum(axis=0) for k in range(12)])
    chrom=ndimage.gaussian_filter1d(chrom,2.0,axis=1)
    positive=clipped.sum(axis=0)>1e-4
    one=normalized(chrom.T)
    guesses=(one@chord.T).argmax(axis=1)
    chrom=chrom/(chrom.sum(axis=0,keepdims=True)+1e-8)
    segments={}
    for start in range(0,int(len(y)/11025)-6,4):
        valid=(t>=start)&(t<start+8)&positive
        if valid.sum()<8:continue
        key=keys@normalized(chrom[:,valid].sum(axis=1))
        ix=int(key.argmax())
        segments[start]=[T[ix%12]+(' major' if ix<12 else ' minor'),
                         round(float(key[:12].max()-key[12:].max()),3),
                         round(float(np.mean(guesses[valid]<12)),3)]
    return segments
if __name__=='__main__':
    saved={}
    for path in sorted(p for p in LIB.iterdir() if p.is_file() and p.suffix.lower() in ('.mp3','.m4a')):
        saved[path.stem]=extract(path)
    (HERE/'harmony.json').write_text(json.dumps(saved),'utf8')
