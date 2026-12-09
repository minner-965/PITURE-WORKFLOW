"""Incremental local CLAP analysis for factory music; cache keyed by SHA-256."""
from runtime_paths import path as runtime_path
import hashlib, json, os, subprocess, sys, types
from pathlib import Path
ROOT=Path(str(runtime_path('workspace')))
LIB=Path(os.environ.get('MIXCUT_MUSIC_ROOT',str(runtime_path('bgm'))))
CACHE=Path(os.environ.get('MIXCUT_MUSIC_ANALYSIS',str(runtime_path('workspace') / 'WHFactory/runtime/mixcut-store/内容生产数据/配乐库/bgm音频分析.json')))
FF=ROOT/'WHFactory/runtime/MixCut/bin/ffmpeg.exe'
sys.path.insert(0,str(ROOT/'WHFactory/project/work/wanwuhui_1125/promo'))
m=types.ModuleType('factory_locations'); m.BUNDLE=ROOT/'WHFactory'; sys.modules['factory_locations']=m
import audition
import numpy as np
from scipy import signal
from transformers import ClapFeatureExtractor

def full_track_features(path):
    """Whole-track signal measures; estimates describe sound, not singing identity."""
    raw=subprocess.check_output([str(FF),'-v','error','-i',str(path),'-ac','1','-ar','12000','-f','f32le','-'])
    y=np.frombuffer(raw,dtype='<f4').astype(np.float64)
    if len(y)<12000: raise ValueError(f'无法读取 {path}')
    _,_,z=signal.stft(y,12000,nperseg=1024,noverlap=768); mag=np.abs(z)
    energy=np.sqrt(np.mean(mag**2,axis=0)); onset=np.maximum(0,np.diff(np.log1p(mag*900),axis=1)).mean(axis=0)
    corr=signal.correlate(onset-onset.mean(),onset-onset.mean(),mode='full',method='fft')[len(onset)-1:]
    span=np.arange(20,42); lag=max(span,key=lambda n:corr[n]-.02*corr[0]*abs(n-29)/10)
    centroid=(mag*np.arange(mag.shape[0])[:,None]).sum(axis=0)/np.maximum(mag.sum(axis=0),1e-12)*12000/1024
    rms=np.sqrt(np.mean(y*y)); dynamic=np.percentile(energy,90)/max(np.percentile(energy,10),1e-12)
    freqs=np.arange(mag.shape[0])*12000/1024
    bins=np.where(freqs>=60)[0]; midi=np.rint(69+12*np.log2(freqs[bins]/440)).astype(int)%12
    chroma=np.bincount(midi,weights=mag[bins].sum(axis=1),minlength=12); chroma=chroma/max(chroma.sum(),1e-12)
    onsets=signal.find_peaks(onset,height=np.median(onset)+np.std(onset),distance=5)[0]
    parts=np.array_split(centroid,4)
    bpm=round(60*12000/256/lag); density=round(float(len(onsets)/(len(y)/12000)),2); bright=round(float(np.median(centroid)),1)
    mood='明快活泼' if bpm>=110 and density>=1.5 else ('舒缓稳健' if bpm<90 and density<1.5 else '明亮稳健')
    return {'version':2,'seconds':round(len(y)/12000,2),'bpm_estimate':bpm, 'rms_dbfs':round(20*np.log10(max(rms,1e-12)),2),'dynamic_ratio_90_10':round(float(dynamic),2),'spectral_centroid_hz':bright,'quarter_centroid_hz':[round(float(np.median(q)),1) for q in parts], 'chroma_energy':[round(float(v),4) for v in chroma], 'transients_per_second':density,'estimated_mood':mood,'method':'full-track STFT; 4 temporal sections, pitch-class energy and onset autocorrelation; mood is heuristic'}

def digest(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''): h.update(chunk)
    return h.hexdigest()

def main():
    try: old=json.loads(CACHE.read_text(encoding='utf-8'))
    except (OSError,ValueError): old={}
    cached={x['sha256']:x for x in old.get('tracks',[]) if x.get('version')==2}
    tracks=[]; refs=net=proc=None
    for p in sorted(LIB.iterdir()):
        if not p.is_file() or p.suffix.lower() not in ('.mp3','.m4a'): continue
        sha=digest(p)
        if sha in cached:
            row=dict(cached[sha]); row['file']=str(p)
            if row.get('full_track_features',{}).get('version')!=2: row['full_track_features']=full_track_features(p)
            tracks.append(row); continue
        if refs is None:
            refs=audition.text_vectors(); net=audition.session(audition.MODELS/'onnx/audio_model_quantized.onnx',3)
            proc=ClapFeatureExtractor.from_pretrained(str(audition.MODELS),local_files_only=True)
        y=audition.archive_audio(p); duration=len(y)/48000
        if duration<1: raise ValueError(f'无法读取 {p}')
        sample=signal.resample_poly(y,1,4); _,_,s=signal.stft(sample,12000,nperseg=1024,noverlap=768)
        mag=np.abs(s); onset=np.maximum(0,np.diff(np.log1p(mag*900),axis=1)).mean(axis=0)
        corr=signal.correlate(onset-onset.mean(),onset-onset.mean(),mode='full')[len(onset)-1:]
        span=np.arange(20,42); rank=max(span,key=lambda n:corr[n]-.02*corr[0]*abs(n-29)/10)
        bpm=round(60*12000/256/rank); stamps=sorted(set([0,max(0,int(duration/2)-5),max(0,int(duration)-10)]))
        values=[]
        for start in stamps:
            clip=y[int(start*48000):int((start+10)*48000)]
            feats=proc(clip,sampling_rate=48000,return_tensors='np')['input_features'].astype('float32')
            vec=audition.unit(net.run(None,{'input_features':feats})[0])[0]
            values.append(audition.score_vectors(vec,refs))
        scores={k:round(sum(v[k] for v in values)/len(values),3) for k in values[0]}
        vocal='疑似人声' if any(v['singing']>=v['instrumental'] for v in values) else '采样未检出明显人声（未做全曲复核）'
        mood='明亮稳健' if scores['contrast']>=10 else '情绪不确定或偏暗'
        row=dict(version=2,file=str(p),sha256=sha,decoded=True,seconds=round(duration,2),bpm_estimate=bpm,rhythm='慢' if bpm<85 else '中速' if bpm<115 else '快',mood=mood,vocal=vocal,scores=scores,sample_scores=values,samples_seconds=stamps,method='CLAP 三段采样；节奏自相关估计，人声不是全曲确认',full_track_features=full_track_features(p))
        tracks.append(row); print(p.name, mood, vocal, flush=True)
    CACHE.parent.mkdir(parents=True,exist_ok=True)
    tmp=CACHE.with_name(CACHE.name+f'.{os.getpid()}.tmp');tmp.write_text(json.dumps({'method':'本地 CLAP 分析与节奏自相关；结果为模型估计','tracks':tracks},ensure_ascii=False,indent=2),encoding='utf-8');os.replace(tmp,CACHE)
if __name__=='__main__':main()
