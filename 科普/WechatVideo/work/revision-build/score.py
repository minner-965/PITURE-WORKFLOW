"""Score an original underscore against the revised cut and prepare mix-ready audio."""
from pathlib import Path
import json, re, subprocess
import numpy as np
from scipy import signal
from scipy.io import wavfile
from scipy.ndimage import uniform_filter1d, maximum_filter1d, gaussian_filter1d

root=Path('work/wx-redesign')
build=Path('work/revision-build')
sample_dir=Path('work/revision-tools/instruments')
ffmpeg=Path('work/hyperframes-tools/ffmpeg/bin/ffmpeg.exe').resolve()
rate=48000
timing=json.loads((root/'timing.json').read_text(encoding='utf-8'))
duration=timing['duration']
n=round(duration*rate)
score=np.zeros((n,2),np.float32)
rng=np.random.default_rng(42061)
def get_pcm(file):
    raw=subprocess.check_output([str(ffmpeg),'-v','error','-i',str(file),'-ar',str(rate),'-ac','1','-f','f32le','-'])
    x=np.frombuffer(raw,dtype='<f4').copy()
    live=np.flatnonzero(np.abs(x)>.0015)
    if live.size:x=x[max(0,live[0]-int(.003*rate)):]
    return x/max(.12,np.max(np.abs(x)))
pitch_base={'C':0,'E':4,'G':7,'A':9}
instruments={}
for file in sample_dir.glob('*.mp3'):
    name,note=file.stem.rsplit('-',1)
    midi=(int(note[1:])+1)*12+pitch_base[note[0]]
    instruments.setdefault(name,{})[midi]=get_pcm(file)
def add(sound,start,gain,pan):
    at=max(0,round(start*rate));count=min(len(sound),n-at)
    if count<=0:return
    e=np.array([np.cos((pan+1)*np.pi/4),np.sin((pan+1)*np.pi/4)],np.float32)
    score[at:at+count]+=sound[:count,None]*gain*e
def play(name,note,time,hold,velocity,pan):
    samples=instruments[name]
    base=min(samples,key=lambda native:abs(native-note))
    source=samples[base];ratio=2**((note-base)/12)
    release=.36 if name in ('vibraphone','electric_piano_1') else .16
    length=min(int((hold+release)*rate),round((len(source)-1)/ratio))
    x=np.interp(np.arange(length)*ratio,np.arange(len(source)),source).astype(np.float32)
    gate=min(length,round(hold*rate))
    if gate<length:x[gate:]*=np.exp(-5*np.linspace(0,1,length-gate))
    add(x,time,velocity,pan)
def pluck_chord(notes,time,hold,velocity):
    for k,note in enumerate(notes):
        play('electric_piano_1',note,time+.012*k,hold,velocity*[.82,.78,.72,.9][k],-.34+.16*k)
def noise_band(length,low,high):
    src=rng.normal(size=length)
    return signal.sosfilt(signal.butter(3,[low,high],btype='bandpass',fs=rate,output='sos'),src)
def drum(kind,at,gain,pan):
    if kind=='kick':
        t=np.arange(int(.27*rate))/rate
        phase=2*np.pi*(52*t+2.8*(1-np.exp(-t/.023)))
        snd=np.sin(phase)*np.exp(-t/.074)+.09*np.sin(phase*2)*np.exp(-t/.05)
    elif kind=='rim':
        t=np.arange(int(.16*rate))/rate
        snd=.50*np.sin(2*np.pi*897*t)*np.exp(-t/.016)+.32*np.sin(2*np.pi*454*t)*np.exp(-t/.024)
        snd+=noise_band(len(t),1200,7300)*np.exp(-t/.028)*.53
    else:
        t=np.arange(int(.12*rate))/rate
        snd=noise_band(len(t),4200,11200)*np.exp(-t/.024)
    snd*=np.minimum(1,t/.0017)
    add(snd.astype(np.float32),at,gain,pan)

# D major. A four-bar resolution ends on the closing evidence list.
D=(38,[54,57,61,64]); A=(37,[52,57,59,61]); Bm=(35,[50,54,57,61]); G=(31,[50,54,57,59])
Em=(40,[55,59,62,66]); Asus=(33,[52,57,59,62]); Df=(42,[54,57,61,64]); G6=(43,[55,59,62,64])
chords=[D,A,Bm,G,Em,Asus,Df,G6,D,A,Bm,G,Em,Asus,Df,G6,Em,G,Asus,D]
beat=(duration-.26)/(4*len(chords))
motifs=[
    [(0.02,74,1.05),(.75,78,.7),(1.5,81,1.25),(3.0,78,.55)],
    [(.5,76,.75),(2.0,73,1.0)],[(.25,74,.85),(1.5,73,.65),(2.5,71,.8)],
    [(.5,71,.8),(2.5,69,.9)],
    [(.05,71,.75),(1.5,74,.8)],[(.75,76,.8),(2.5,73,.7)],
    [(.5,74,1.2)],[(.25,71,.7),(1.5,69,.65),(3.25,73,.6)]]
for b,(bass,notes) in enumerate(chords):
    start=.02+b*4*beat
    at=lambda pos:start+pos*beat
    last=b==len(chords)-1
    pluck_chord(notes,at(0),beat*(3.8 if last else 1.45),.31)
    if last:
        play('acoustic_bass',bass,at(0),beat*3,.48,-.05)
        for pos,pitch in [(0,74),(.52,78),(1.05,81)]:
            play('acoustic_guitar_nylon',pitch,at(pos),beat*(3.65-pos),.36 if pos==0 else .23,.16)
        play('vibraphone',74,at(2),beat*1.75,.14,-.14)
        break
    pluck_chord(notes,at(2.55),beat*.8,.16)
    for pos,pitch,lev in [(0,bass,.55),(1.45,bass+12,.19),(2.62,bass+7,.30),(3.45,bass+12,.15)]:
        play('acoustic_bass',pitch,at(pos),beat*(1.10 if pos==0 else .44),lev,-.04)
    for k,pos in enumerate([.53,1.53,2.03,3.03,3.54]):
        pitch=notes[[0,2,1,3,2][k]]+12
        play('acoustic_guitar_nylon',pitch,at(pos)+rng.uniform(-.01,.01),beat*.63,.15*(1.06 if k in [0,3] else .83),.29)
    outline=motifs[b%8] if b<19 else [(0,74,1.0)]
    for pos,pitch,length in outline:
        play('vibraphone',pitch,at(pos),beat*length,.225 if b in (0,1) else .145,-.18)
    for pos in [0,2.52] if b%4!=3 else [0,2,3.50]:drum('kick',at(pos),.56 if pos==0 else .34,0)
    for pos in [1.02,3.02]:drum('rim',at(pos),.28 if b>0 else .18,.08)
    if b not in [7,15]:
        for h in range(8):
            drum('hat',at(h/2+.015)+rng.uniform(-.006,.006),.062 if h%2 else .036,-.22 if h%2 else .15)
# Small room reflections give the keys and strings a common space.
dry=score.copy()
for delay,amount,cross in [(.034,.080,True),(.051,.060,False),(.087,.045,True),(.134,.037,False),(.201,.025,True),(.31,.016,False)]:
    shift=round(delay*rate);tail=dry[:-shift,::-1] if cross else dry[:-shift]
    score[shift:]+=tail*amount
score=signal.sosfilt(signal.butter(2,42,'high',fs=rate,output='sos'),score,axis=0).astype(np.float32)
end_ramp=round(1.26*rate)
score[-end_ramp:]*=(.5+.5*np.cos(np.linspace(0,np.pi,end_ramp)))[:,None]
score[:round(.025*rate)]*=np.linspace(0,1,round(.025*rate))[:,None]

# Centre the voice and allow the music to rise in phrase gaps and at both ends.
sr,speech=wavfile.read(build/'voice-timed.wav')
speech=signal.resample_poly(speech,rate,sr).astype(np.float32)[:n]
if len(speech)<n:speech=np.pad(speech,(0,n-len(speech)))
block=480
padded=np.pad(speech,(0,(-len(speech))%block))
rms=np.sqrt(np.mean(padded.reshape(-1,block)**2,axis=1)+1e-15)
activity=gaussian_filter1d(maximum_filter1d(np.clip((20*np.log10(rms)+40)/20,0,1),size=25),sigma=6)
duck=np.interp(np.arange(n)/block,np.arange(len(activity)),activity)
music=score*10**((-4.0*duck)/20)[:,None]
voice=np.stack((speech,speech),axis=-1)
def loudness(array,label):
    f=build/(label+'-measure.wav');wavfile.write(f,rate,array.astype('float32'))
    p=subprocess.run([str(ffmpeg),'-hide_banner','-nostats','-i',str(f),'-af','loudnorm=I=-16:TP=-1.2:LRA=8:print_format=json','-f','null','NUL'],capture_output=True)
    return json.loads(re.findall(r'\{[^{}]*"input_i"[^{}]*\}',p.stderr.decode(errors='replace'))[-1])
def to_lufs(array,label,target):
    reading=loudness(array,label)
    return array*(10**((target-float(reading['input_i']))/20))
voice=to_lufs(voice,'speech',-17.2)
music=to_lufs(music,'music',-23.0)
mix=voice+music
level=loudness(mix,'sum')
gain=10**((-15.9-float(level['input_i']))/20)
# Common look-ahead gain for rare coincident peaks. Both stems always sum to the master.
peak=np.max(np.abs(mix*gain),axis=1)
pa=np.pad(peak,(0,(-len(peak))%240))
env=maximum_filter1d(np.max(pa.reshape(-1,240),axis=1),size=13)
safe=np.minimum(1,10**(-1.45/20)/np.maximum(env,1e-8))
limit=np.interp(np.arange(n)/240,np.arange(len(safe)),safe).astype(np.float32)
voice=(voice*gain*limit[:,None]).astype('float32');music=(music*gain*limit[:,None]).astype('float32')
def write_stem(name,x):
    wavfile.write(root/'assets/audio'/name,rate,np.rint(np.clip(x,-.9999,.9999)*32767).astype('<i2'))
write_stem('narration.wav',voice);write_stem('score.wav',music)
mix=voice+music
wavfile.write(build/'reference-mix.wav',rate,mix.astype('float32'))
report={key:loudness(arr,key+'-final') for key,arr in [('speech',voice),('music',music),('mix',mix)]}
report['bpm']=round(60/beat,3);report['duration']=duration
(build/'audio-qa.json').write_text(json.dumps(report,indent=2),encoding='utf8')
print({k:[report[k]['input_i'],report[k]['input_tp']] for k in ['speech','music','mix']})

