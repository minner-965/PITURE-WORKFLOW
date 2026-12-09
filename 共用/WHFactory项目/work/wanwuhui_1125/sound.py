import difflib
import json
import math
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
from pypinyin import lazy_pinyin
from scipy import signal
from scipy.io import wavfile

from brief import FILMS, LIB, ROOT, plain
from media_index import FF
sys.path.insert(0, str(ROOT.parent/'voicestudio'))
from finish import asr_many

RATE = 48000
PACING = {
    '01': [.92,.02,.26,.90,.08,.82,1.0,.82,.74,.04,.96,.83,.4,.12,0],
    '02': [.84,.04,.64,.18,.84,.64,.80,.24,.63,.52,1.04,.03,.96,.18,0],
    '03': [.85,.28,.08,.95,.14,.12,.96,.25,.20,.99,.42,.42,.74,.14,.72,0],
}

def save(path, obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf8')

def clean(text):
    return ''.join(ch for ch in text if ch.isalnum())

def locate(lines, info):
    target = ''.join(clean(plain(t)) for t in lines)
    char, times = [], []
    for tok, t in zip(info['tokens'], info['timestamps']):
        tok = clean(tok)
        for j,c in enumerate(tok):
            char.append(c); times.append(float(t)+j*.04)
    heard=''.join(char)
    if not target or not heard:
        return 0, [], [], [], heard
    syll=lambda s: lazy_pinyin(s,errors=lambda raw:list(raw))
    matcher=difflib.SequenceMatcher(None,syll(target),syll(heard),autojunk=False)
    pts,ts=[],[]
    for i,j,n in matcher.get_matching_blocks():
        pts.extend(range(i,i+n)); ts.extend(times[j:j+n])
    if not pts: return 0,[],[],[],heard
    if pts[0]>0:
        pts.insert(0,0);ts.insert(0,times[0])
    if pts[-1]<len(target)-1:
        pts.append(len(target)-1);ts.append(times[-1])
    mapped=np.interp(np.arange(len(target)),pts,ts)
    offsets=np.cumsum([0]+[len(clean(plain(line))) for line in lines])
    mismatches=[(target[i:j],heard[a:b]) for op,i,j,a,b in matcher.get_opcodes() if op!='equal']
    return matcher.ratio(), mapped, offsets, mismatches, heard

def read(path):
    sr,x=wavfile.read(path)
    assert x.dtype==np.int16
    x=x.astype(np.float64)/32768
    if x.ndim>1:x=x.mean(axis=1)
    if sr!=RATE:
        div=math.gcd(sr,RATE)
        x=signal.resample_poly(x,RATE//div,sr//div)
    return x

def rms(x):
    return math.sqrt(float(np.mean(x*x))+1e-14)

def leveled(x):
    n=RATE//100
    e=np.sqrt(np.mean(x[:len(x)//n*n].reshape(-1,n)**2,axis=1))
    active=np.flatnonzero(e>max(.003,np.percentile(e,85)*.042))
    start=max(0,int((active[0]-6)*n))
    end=min(len(x),int((active[-1]+12)*n))
    x=signal.sosfilt(signal.butter(2,60,fs=RATE,btype='highpass',output='sos'),x)
    gain=np.clip(.136/(np.mean(e[e>max(.012,np.percentile(e,85)*.20)]**2)**.5),.62,1.62)
    x*=gain
    return x,start,end

def split_before(x, last, following):
    gap=max(.012,following-last)
    a=max(.012,last+min(.10,.36*gap))
    b=max(a+.003,following-min(.022,.13*gap))
    samples=np.arange(int(a*RATE),int(b*RATE)+1,round(.003*RATE))
    def level(i):
        return rms(x[max(0,i-360):min(len(x),i+360)])
    idx=min(samples,key=lambda v: max(.002,level(v)) + .0015*abs(v-(a+b)*RATE/2)/max(1,len(samples)*144))
    return int(idx),level(idx)

def pcm(path, x):
    wavfile.write(path,RATE,np.clip(np.rint(x*32767),-32767,32767).astype('<i2'))

def build_voice(code):
    film=FILMS[code]; folder=ROOT/code
    parts=[]; qa=[]
    for j,lines in enumerate(film['blocks']):
        candidates=sorted(folder.glob(f'p{j}*.wav'))
        candidates=[f for f in candidates if re.fullmatch(r'p[0-9][a-z]?',f.stem)]
        asr_many(candidates)
        options=[]
        for file in candidates:
            data=json.loads(file.with_suffix('.asr.json').read_text('utf8'))
            score,marks,idx,diffs,heard=locate(lines,data)
            exact=difflib.SequenceMatcher(None,clean(''.join(map(plain,lines))),clean(heard),autojunk=False).ratio()
            options.append((score+.03*exact,file,score,marks,idx,diffs,heard))
        preferred={('02',0):'p0e.wav',('03',0):'p0b.wav'}.get((code,j))
        _,file,sc,marks,idx,diffs,heard=next((o for o in options if o[1].name==preferred),max(options,key=lambda p:p[0]))
        print('Voice',code,j,file.name,round(sc,3),diffs,heard,flush=True)
        if sc < .93: raise ValueError(f'{file.name} {diffs} requires a pickup')
        source=json.loads(file.with_suffix('.source.json').read_text('utf8'))
        qa.append(dict(file=file.name,profile=source['profile'],engine=source['engine'],reference=''.join(map(plain,lines)),heard=heard,phonetic_score=round(sc,4),differences=diffs))
        x,left,right=leveled(read(file))
        edges=[left]; levels=[]
        for c in idx[1:-1]:
            e,v=split_before(x,marks[c-1],marks[c])
            edges.append(e);levels.append(v)
        edges.append(right); levels.append(0)
        for i,line in enumerate(lines):
            a,b=edges[i:i+2]
            assert b>a
            parts.append(dict(x=x[a:b].copy(),line=line,can_pause=levels[i]<.030,
                              vo=max(0,(marks[idx[i]]*RATE-a)/RATE),
                              last=min((b-a)/RATE,(marks[idx[i+1]-1]*RATE-a)/RATE+.23)))
    save(folder/'voice-check.json',qa)
    head=.38; tail=1.42
    intrinsic=sum(len(p['x'])/RATE for p in parts)
    spare=film['seconds']-head-tail-intrinsic
    weights=np.array([w if p['can_pause'] else 0 for p,w in zip(parts,PACING[code])],dtype=float)
    if not (1 < spare < 21 and weights.sum()>0):
        raise ValueError(f'Pacing {code} {intrinsic} {weights}')
    gaps=spare*weights/weights.sum()
    # Sustain the on-screen comparison through pauses without splitting a continuous word.
    pieces=[np.zeros(round(head*RATE))]; cursor=len(pieces[0]); timeline=[]
    for i,(p,gap) in enumerate(zip(parts,gaps)):
        x=p['x']
        if i==0 or gaps[i-1]>0:
            n=min(len(x),round(.007*RATE)); x[:n]*=np.linspace(0,1,n)
        if gap>0 or i==len(parts)-1:
            n=min(len(x),round(.012*RATE)); x[-n:]*=np.linspace(1,0,n)
        t=cursor/RATE
        pieces.append(x);cursor+=len(x)
        quiet=np.zeros(round(gap*RATE));pieces.append(quiet);cursor+=len(quiet)
        timeline.append(dict(text=plain(p['line']),lines=p['line'].split('|'),voice_start=round(t+p['vo'],3),
                             voice_end=round(t+p['last'],3),start=round(t,3),end=round(cursor/RATE,3),
                             added_pause=round(float(gap),3)))
    remain=round(film['seconds']*RATE)-cursor
    assert remain>0
    pieces.append(np.zeros(remain)); timeline[0]['start']=0
    timeline[-1]['end']=film['seconds']
    nparts=np.concatenate(pieces); pcm(folder/'narration.wav',nparts)
    save(folder/'cues.json',timeline)
    return nparts

def analyse(path):
    cmd=[FF,'-hide_banner','-nostdin','-i',str(path),'-vn','-af','loudnorm=I=-16:TP=-1.2:LRA=9:print_format=json','-f','null','-']
    data=subprocess.run(cmd,capture_output=True,check=True).stderr.decode('utf8','replace')
    return json.loads(data[data.rindex('{'):data.rindex('}')+1])

def music_mix(code, voice):
    f=ROOT/code; seconds=FILMS[code]['seconds']
    # 归档复现：使用本片已保存的原配乐凭证，不再按历史前缀选新曲。
    receipt=f/'mix-check.json'
    if not receipt.is_file(): raise ValueError('归档复现缺少原片配乐凭证；新片请使用 MixCut')
    saved=json.loads(receipt.read_text('utf8')); track=Path(saved['track']); start=float(saved['start'])
    if not track.is_file(): raise ValueError('归档原配乐不可用')
    args=[FF,'-v','error','-nostdin','-ss',str(start),'-i',str(track),'-t',str(seconds),'-ar',str(RATE),'-ac','2',
          '-af','highpass=f=47,equalizer=f=2300:t=q:w=0.85:g=-2.8','-f','f32le','-']
    music=np.frombuffer(subprocess.check_output(args,stderr=subprocess.DEVNULL),dtype='<f4').reshape(-1,2).astype(float)
    assert len(music)>=len(voice)-150
    if len(music)<len(voice):music=np.pad(music,((0,len(voice)-len(music)),(0,0)))
    music=music[:len(voice)].copy()
    pcm(f/'music-level.wav',music)
    mv=float(analyse(f/'music-level.wav')['input_i']); vv=float(analyse(f/'narration.wav')['input_i'])
    block=480
    vblocks=voice.reshape(-1,block)
    energy=np.sqrt(np.mean(vblocks**2,axis=1))
    target=np.clip((20*np.log10(energy+1e-8)+45)/18,0,1)
    target=np.maximum(target,np.r_[target[4:],np.zeros(4)]) # anticipate a word by 40 ms
    env=np.empty_like(target); val=0
    for i,s in enumerate(target):
        val+= (s-val)*(.36 if s>val else .027); env[i]=val
    envelope=np.interp(np.arange(len(voice)),np.arange(len(env))*block,env)
    mg=10**((-23.0-mv)/20)*10**(-6.7*envelope/20)
    mg[:round(.30*RATE)]*=np.linspace(0,1,round(.30*RATE))
    mg[-round(1.22*RATE):]*=np.linspace(1,0,round(1.22*RATE))
    music*=mg[:,None]; dry=voice*10**((-16.25-vv)/20)
    from promo_balance import master_stems
    from promo.remix import foreground_curve
    rules=json.loads((Path(__file__).parent/'制作规则.json').read_text(encoding='utf-8'))['music']
    active=foreground_curve(voice)>.65
    music*=rms(dry[active])/(rms(music[active])*10**(rules['speaking_margin_target_db']/20))
    result=master_stems(f,dry,music,active,rules)
    save(f/'mix-check.json',dict(track=str(track),start=start,**result))
    print('Mixed',code,'speech above music dB',result['speaking_margin_db'],flush=True)

if __name__=='__main__':
    for code in (sys.argv[1:] or FILMS):
        music_mix(code,build_voice(code))
