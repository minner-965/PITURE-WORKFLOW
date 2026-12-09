"""Build the voice timeline from complete, naturally inflected Mandarin sentences."""
from pathlib import Path
from math import ceil
from html import escape
import json
import re
import wave
import numpy as np
from scipy import signal
from scipy.ndimage import uniform_filter1d
from scipy.io import wavfile

root=Path('work/wx-redesign')
build=Path('work/revision-build')
scenes=json.loads((build/'narrative.json').read_text(encoding='utf-8-sig'))
rate=24000
fps=30
track=np.zeros(rate*150,np.float32)
cursor=0.0
timeline=[]
captions=[]
scene_names=['开场提问','半成品进口','境外灌装后复进口','认定原产地','申报材料']
for index,scene in enumerate(scenes):
    scene_start=cursor
    cursor += 1.09 if index==0 else .20
    details=[]
    for j,line in enumerate(scene['lines'],1):
        sr,pcm=wavfile.read(build/'voice-clips'/f"{scene['id']}-{j}.wav")
        assert sr==rate
        x=pcm.astype(np.float32)/32768
        x=signal.sosfilt(signal.butter(2,65,fs=rate,btype='high',output='sos'),x)
        env=np.sqrt(np.maximum(0,uniform_filter1d(x*x, size=round(.015*rate))))
        speech=np.flatnonzero(env>max(.0022,env.max()*.012))
        if not speech.size:
            raise ValueError(line['spoken'])
        head=max(0,speech[0]-round(.045*rate))
        tail=min(len(x),speech[-1]+round(.09*rate))
        x=x[head:tail]
        env=env[head:tail]
        ramp=round(.012*sr)
        x[:ramp]*=np.linspace(0,1,ramp)
        x[-ramp:]*=np.linspace(1,0,ramp)
        shift=round(cursor*sr)
        track[shift:shift+len(x)]=x
        dur=len(x)/sr
        phrases=line['captions']
        lengths=[len(re.sub(r'[^\w]','',s)) for s in phrases]
        cuts=[0.]
        for k in range(1,len(phrases)):
            guess=dur*sum(lengths[:k])/sum(lengths)
            slack=min(.67,dur*.19)
            lo=max(cuts[-1]+.47,guess-slack)
            hi=min(dur-.49,guess+slack)
            times=np.arange(lo,hi,.01)
            amp=env[np.minimum((times*rate).astype(int),len(env)-1)]
            # Within a natural pause, choose the point near the next phrase.
            costs=np.maximum(-52,20*np.log10(amp+1e-7)) + 9*np.abs(times-guess)/slack
            cut=float(times[np.argmin(costs)])
            cuts.append(cut)
        cuts.append(dur)
        for k,phrase in enumerate(phrases):
            start=max(scene_start,cursor+cuts[k]-.035)
            end=cursor+cuts[k+1]-.045 if k+1<len(phrases) else cursor+dur+.065
            captions.append({'start':round(start,3),'end':round(end,3),'text':phrase,'scene':scene['id']})
        details.append({'text':line['spoken'],'start':round(cursor-scene_start,3),'end':round(cursor+dur-scene_start,3)})
        cursor+=dur+(.18 if j<len(scene['lines']) else 0)
    cursor=ceil((cursor+(.30 if index<4 else 1.45))*fps)/fps
    timeline.append({'id':scene['id'],'title':scene_names[index],'start':round(scene_start,6),
                     'duration':round(cursor-scene_start,6),'lines':details})
duration=cursor
wavfile.write(build/'voice-timed.wav',rate,track[:round(duration*rate)])
data={'fps':fps,'duration':round(duration,6),'scenes':timeline,'captions':captions}
(root/'timing.json').write_text(json.dumps(data,indent=2,ensure_ascii=False),encoding='utf-8')
def stamp(t):
    ms=round(t*1000); minutes,rem=divmod(ms,60000);sec,rest=divmod(rem,1000)
    return f"00:{minutes:02d}:{sec:02d},{rest:03d}"
srt='\n\n'.join(f"{i}\n{stamp(c['start'])} --> {stamp(c['end'])}\n{c['text']}" for i,c in enumerate(captions,1))+'\n'
(root/'中文字幕.srt').write_text(srt,encoding='utf-8-sig')
assert all(a['end']<=b['start'] for a,b in zip(captions,captions[1:]))
print('Duration',duration, 'scenes',[(s['id'],s['start'],s['duration']) for s in timeline],'cues',len(captions))
