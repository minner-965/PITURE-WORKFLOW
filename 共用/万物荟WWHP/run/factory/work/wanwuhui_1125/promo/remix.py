import hashlib
import json
import math
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
from scipy import signal
from scipy.io import wavfile

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from brief import FILMS,LIB,PUBLIC,ROOT
from media_index import FF,probe
from sound import RATE,analyse,pcm,save

FINAL=PUBLIC.parent/'万物荟跨境口播三条-企业宣传配乐版'

def ffread(path,*opts,rate=48000,channels=2):
    cmd=[FF,'-nostdin','-v','error',*opts,'-i',str(path),'-map','0:a:0','-ac',str(channels),'-ar',str(rate),'-f','f32le','-']
    wav=np.frombuffer(subprocess.check_output(cmd,stderr=subprocess.DEVNULL),'<f4')
    return wav.reshape(-1,channels)

def anchor(archive,rough,estimated,length):
    sr=22050; x=ffread(archive,rate=sr,channels=1).ravel()
    freq,t,z=signal.stft(x,sr,nperseg=1024,noverlap=804)
    spec=np.abs(z); bands=[]
    for f1,f2 in [(40,180),(180,2300),(2300,8500)]:
        s=np.log1p(1000*spec[(freq>=f1)&(freq<f2)])
        flux=np.maximum(np.diff(s,axis=1,prepend=s[:,:1]),0).mean(axis=0)
        bands.append(flux/(np.percentile(flux,92)+1.e-6))
    pulse=.39*bands[0]+.36*bands[1]+.25*bands[2]
    local=(t>=max(0,rough-4))&(t<rough+length+3)
    hop=(t[1]-t[0]); q=pulse[local].copy();q-=q.mean()
    ac=signal.correlate(q,q,mode='full')[len(q)-1:];ac/=max(ac[0],1.e-10)
    def ratefit(tempo):
        lag=60/(tempo*hop)
        return sum(w*np.interp(k*lag,np.arange(len(ac)),ac) for k,w in ((1,.5),(2,.32),(4,.18)))-.10*abs(math.log2(tempo/estimated))
    bpm=max(np.arange(max(72,.87*estimated),min(150,1.16*estimated),.15),key=ratefit)
    beat=60/bpm
    mid=int(np.searchsorted(t,rough)); search=round(1.8*beat/hop)
    indices=np.arange(max(1,mid-search),min(len(t)-1,mid+search))
    def start_score(i):
        # A downbeat already in the full arrangement gives the opening an immediate rhythmic identity.
        on=sum(np.max(pulse[max(0,i+round(j*beat/hop)-2):i+round(j*beat/hop)+3])*w for j,w in [(0,.66),(1,.20),(2,.08),(4,.06)])
        return on+.14*bands[0][i]-.10*abs(t[i]-rough)
    chosen=int(max(indices,key=start_score))
    start=max(0,round(float(t[chosen])-.032,3))
    assert start+length < len(x)/sr+.015
    return start,round(float(bpm),1)

def rms(x):return math.sqrt(float(np.mean(np.asarray(x,dtype=float)**2))+1e-15)

def foreground_curve(voice):
    frame=480; e=np.sqrt(np.mean(voice.reshape(-1,frame)**2,axis=1))
    present=np.clip((20*np.log10(e+1e-8)+45)/18,0,1)
    anticipatory=np.maximum(present,np.r_[present[5:],np.zeros(5)])
    env=np.empty_like(present); state=0
    for i,v in enumerate(anticipatory):
        state+=(v-state)*(.36 if v>state else .023)
        env[i]=state
    return np.interp(np.arange(len(voice)),np.arange(len(e))*frame,env)

def video_hash(path):
    cmd=[FF,'-nostdin','-v','error','-i',str(path),'-map','0:v:0','-c:v','copy','-f','hash','-hash','sha256','-']
    return subprocess.check_output(cmd,stderr=subprocess.DEVNULL,text=True).strip()

def render(code):
    f=HERE/code;f.mkdir(exist_ok=True,parents=True)
    seconds=FILMS[code]['seconds']
    sr,v=wavfile.read(ROOT/code/'narration.wav'); assert sr==RATE and v.ndim==1 and len(v)==RATE*seconds
    voice=v.astype(float)/32768
    wav=ROOT/code/'narration.wav'
    receipt=f/'verification.json'
    if not receipt.is_file(): raise ValueError('归档复现缺少原片凭证；新片请使用 MixCut')
    saved=json.loads(receipt.read_text('utf8')); source=Path(saved['source'])
    if not source.is_file(): raise ValueError('归档原配乐不可用')
    start=float(saved['source_start']); bpm=float(saved['bpm'])
    # Room for speech consonants and less sub-bass on phone speakers.
    filt=('highpass=f=65,equalizer=f=125:t=q:w=0.8:g=-1.2,equalizer=f=2300:t=q:w=0.9:g=-2.5,'
          'acompressor=threshold=0.21:ratio=1.45:attack=22:release=180')
    cmd=[FF,'-nostdin','-v','error','-ss',str(start),'-i',str(source),'-t',str(seconds),
         '-map','0:a:0','-af',filt,'-ar',str(RATE),'-ac','2','-f','f32le','-']
    bed=np.frombuffer(subprocess.check_output(cmd,stderr=subprocess.DEVNULL),'<f4').reshape(-1,2).astype(float)
    assert len(bed)>=len(voice)-100
    if len(bed)<len(voice):bed=np.pad(bed,((0,len(voice)-len(bed)),(0,0)))
    bed=bed[:len(voice)]
    pcm(f/'arranged.wav',bed)
    bg_loud=float(analyse(f/'arranged.wav')['input_i'])
    sp_loud=float(analyse(wav)['input_i'])
    dry=voice*10**((-16.2-sp_loud)/20)
    env=foreground_curve(voice)
    gain=10**((-21.8-bg_loud-5.35*env)/20)
    intro=round(.13*RATE);out=round(min(1.45,2.25*60/bpm)*RATE)
    gain[:intro]*=np.sin(np.linspace(0,np.pi/2,intro))
    gain[-out:]*=np.sin(np.linspace(np.pi/2,0,out))**1.35
    music=bed*gain[:,None]
    total=dry[:,None]+music
    # Preserve the energy of the selected excerpt and the original voice timing.
    total.astype('<f4').tofile(f/'sum.f32')
    subprocess.run([FF,'-nostdin','-v','error','-y','-ar',str(RATE),'-ac','2','-f','f32le','-i',str(f/'sum.f32'),
                    '-af','alimiter=limit=0.87:attack=5:release=80:level=false:latency=1',
                    '-c:a','pcm_s16le',str(f/'limited.wav')],check=True)
    mixlevel=analyse(f/'limited.wav')
    tweak=min(-16.0-float(mixlevel['input_i']),-1.25-float(mixlevel['input_tp']))
    subprocess.run([FF,'-nostdin','-v','error','-y','-i',str(f/'limited.wav'),'-af',f'volume={tweak:.3f}dB',
                    '-c:a','pcm_s16le',str(f/'mix.wav')],check=True)
    name=code+'-'+FILMS[code]['name']+'.mp4'; original=PUBLIC/name
    FINAL.mkdir(parents=True,exist_ok=True)
    out_file=f/'checked.mp4'
    subprocess.run([FF,'-nostdin','-v','error','-y','-i',str(original),'-i',str(f/'mix.wav'),
                    '-map','0:v:0','-map','1:a:0','-c:v','copy','-c:a','aac','-b:a','224k','-ar',str(RATE),'-ac','2',
                    '-metadata','title='+FILMS[code]['name']+'｜企业宣传配乐版','-movflags','+faststart',str(out_file)],check=True)
    meta=probe(out_file); old=probe(original)
    picture=next(s for s in meta['streams'] if s['codec_type']=='video')
    prev=next(s for s in old['streams'] if s['codec_type']=='video')
    track=next(s for s in meta['streams'] if s['codec_type']=='audio')
    assert (picture['width'],picture['height'],picture['nb_frames'],picture['duration'])==(1080,1920,prev['nb_frames'],prev['duration'])
    assert abs(float(track['duration'])-seconds)<.025
    old_hash=video_hash(original); assert video_hash(out_file)==old_hash
    delivered=ffread(out_file);sr,ref=wavfile.read(f/'mix.wav');ref=ref.astype(float)/32768
    assert sr==RATE and abs(len(delivered)-len(ref))<1200
    n=min(len(ref),len(delivered))
    corr=float(np.corrcoef(delivered[:n:4,0],ref[:n:4,0])[0,1])
    assert corr>.986
    loud=analyse(out_file)
    assert -16.6<float(loud['input_i'])<-15.3 and float(loud['input_tp'])<-.75
    talking=env>.65
    delta=20*np.log10(rms(dry[talking])/rms(music[talking]))
    assert 9<delta<19
    # Decode all streams as a final container and playback integrity check.
    subprocess.run([FF,'-nostdin','-v','error','-xerror','-threads','3','-i',str(out_file),'-map','0:v:0','-map','0:a:0','-f','null','-'],check=True)
    final=FINAL/name
    os.replace(out_file,final)
    save(f/'verification.json',dict(file=str(final),source=str(source),previous_track=old_source.name,source_start=start,
         bpm=bpm,duration=seconds,frames=int(picture['nb_frames']),encoded_video_hash=old_hash,loudness=loud,
         speech_over_bed_db=round(float(delta),2),aac_correlation=round(corr,6),voice_sha256=hashlib.sha256(wav.read_bytes()).hexdigest()))
    print('Updated',code,source.stem[:7],start,bpm,delta,loud['input_i'],corr,flush=True)

if __name__=='__main__':
    from produce_final import main
    main()
