import io
import json
import os
import subprocess
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage, signal

from brief import LIB, ROOT

BIN = Path(os.environ['LOCALAPPDATA']) / 'Programs/MixCut/bin'
if not (BIN/'ffmpeg.exe').is_file() or not (BIN/'ffprobe.exe').is_file():
    BIN = next((p/'矩阵制片/程序/MixCut/bin' for p in Path(__file__).resolve().parents
                if (p/'矩阵制片/程序/MixCut/bin/ffmpeg.exe').is_file()
                and (p/'矩阵制片/程序/MixCut/bin/ffprobe.exe').is_file()), BIN)
FF, FP = str(BIN/'ffmpeg.exe'), str(BIN/'ffprobe.exe')
@lru_cache(maxsize=2)
def legacy_index(path):
    return json.loads(path.read_text('utf8'))

def asset(key):
    if ':' in key:
        kind, n = key.split(':')
        indexed = legacy_index(ROOT.parent/'trial/picks/index.json')
        return Path(indexed[kind][int(n)])
    library = legacy_index(Path.home()/'Documents/Codex/2026-11-24/h/work/account-series/2025-2026/素材索引/library.json')
    return LIB.parent / library[key]['path']

def probe(p):
    return json.loads(subprocess.check_output([FP,'-v','error','-show_streams','-show_format','-of','json',str(p)]))

def sample(p, t, vf):
    args = [FF,'-nostdin','-v','error','-ss',f'{t:.3f}','-threads','1','-i',str(p),'-frames:v','1','-filter_threads','1',
            '-vf',vf,'-threads','1','-c:v','mjpeg','-f','image2pipe','-']
    return Image.open(io.BytesIO(subprocess.check_output(args,stderr=subprocess.DEVNULL))).convert('RGB')

def sheets():
    groups = [
        ['3701bf6b18e7','18efc663ad46','8d5f9684a05e','8e0097425609','factory:16','factory:21','vertical:8','factory:37'],
        ['fddf237c902c','05754bda303b','factory:2','factory:11','factory:30','factory:32','expo:10','factory:3'],
        ['e128d58bcb23','619dbadb6d0a','business:0','factory:33','vertical:22','vertical:3','factory:35','expo:4'],
    ]
    for i, keys in enumerate(groups):
        sheet=Image.new('RGB',(5*149,len(keys)*108),(31,33,31)); d=ImageDraw.Draw(sheet)
        for j,key in enumerate(keys):
            path=asset(key); dur=float(probe(path)['format']['duration'])
            for k,pos in enumerate([.06,.28,.50,.72,.91]):
                t=min(dur-.1,max(.08,dur*pos))
                try:
                    im=sample(path,t,'scale=146:88:force_original_aspect_ratio=decrease')
                    sheet.paste(im,(k*149+(146-im.width)//2,j*108))
                except Exception:
                    continue
                d.text((k*149+3,j*108+88),f'{key} {t:.1f}',fill='white')
        sheet.save(ROOT/f'library-{i}.jpg',quality=91)

def music():
    report=[]
    for f in sorted(p for p in (LIB/'配乐'/'bgm').iterdir() if p.is_file() and p.suffix.lower() in ('.mp3', '.m4a')):
        dur=float(probe(f)['format']['duration'])
        start=min(14, max(0, (dur-35)/3))
        raw=subprocess.check_output([FF,'-v','error','-nostdin','-ss',str(start),'-i',str(f),'-t','34',
            '-map','0:a:0','-ac','1','-ar','11025','-f','f32le','-'],stderr=subprocess.DEVNULL)
        y=np.frombuffer(raw,'<f4').astype(float)
        freq,t,s=signal.stft(y,11025,nperseg=1024,noverlap=768)
        mag=np.abs(s)
        harm=ndimage.median_filter(mag,size=(1,13))
        perc=ndimage.median_filter(mag,size=(15,1))
        harmonic=float(np.sum(mag**2*harm**2/(harm**2+perc**2+1e-14))/(np.sum(mag**2)+1e-14))
        low=float(np.sum(mag[(freq>=35)&(freq<150)]**2)/np.sum(mag**2))
        centroid=float(np.mean((np.sum(freq[:,None]*mag,axis=0))/(np.sum(mag,axis=0)+1e-9)))
        onset=np.maximum(0,np.diff(np.log1p(mag*900),axis=1)).mean(axis=0)
        mx=signal.correlate(onset-onset.mean(),onset-onset.mean(),mode='full')[len(onset)-1:]
        span=np.arange(17,36); rank=max(span,key=lambda n:mx[n]-.02*mx[0]*abs(n-26)/10)
        times=np.sqrt(np.mean(y[:len(y)//1102*1102].reshape(-1,1102)**2,axis=1))
        dyn=float(20*np.log10((np.percentile(times,90)+1e-8)/(np.percentile(times,15)+1e-8)))
        item=dict(key=f.stem,duration=round(dur,1),bpm=round(60*11025/256/rank),pulse=round(mx[rank]/mx[0],2),
                  harmonic=round(harmonic,2),bass=round(low,2),brightness=round(centroid),dynamic=round(dyn,1))
        report.append(item)
        print(f.stem[:6], str(item)[52:],flush=True)
    (ROOT/'music-library.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),'utf8')

if __name__=='__main__':
    import sys
    {'sheets':sheets,'music':music}[sys.argv[1]]()
