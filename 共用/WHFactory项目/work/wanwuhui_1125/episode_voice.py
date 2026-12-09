"""Record the chosen VoiceStudio character and align the paced narration."""
from caption_bridge import display_caption, display_captions
from pathlib import Path
import hashlib
import re
import subprocess

import numpy as np
from scipy.ndimage import binary_closing, median_filter

from brief import FILMS, ROOT
from cut import FPS
from media_index import FF
from record import take
from single_line import load
from sound import RATE, asr_many, clean, leveled, locate, pcm, read, save
from voice_tempo import inspect_pauses, pitch_hz


def trace(path):
    info=load(path.with_suffix('.asr.json'))
    info['tokens']=[str(t).replace('60','六十') for t in info['tokens']]
    return info


def reference_cadence(episode):
    intervals=[]
    selected=load(ROOT/episode/'voice-check.json')
    for lines,source in zip(FILMS[episode]['blocks'],selected):
        _,times,_,_,_=locate(lines,trace(ROOT/episode/source['file']))
        intervals.extend(np.minimum(np.diff(times),.36))
    return float(np.mean(intervals))


def prepare_pickup(code,index,content,speaker,folder,review):
    """Join two checked reads of the same line at a pause between phrases."""
    edit=review['pickup']
    output=folder/review['name']
    from contextlib import ExitStack
    from render import Speech
    with ExitStack() as stack:
        identity = Speech(stack).voice_identity(speaker['name'])
    if output.is_file() and output.with_suffix('.source.json').is_file():
        saved = load(output.with_suffix('.source.json'))
        if saved.get('identity') == identity and saved.get('sha256') == hashlib.sha256(output.read_bytes()).hexdigest() == review['sha256']:
            return
    sources=[]
    for key in ('prefix','suffix'):
        part=edit[key]
        take(code,index,content,name=part['stem'],seed=part['seed'],folder=folder,speaker=speaker,
             spoken_text=part.get('spoken_text'))
        sources.append(read(folder/(part['stem']+'.wav')))
    first=sources[0][:round(edit['prefix_end']*RATE)].copy()
    second=sources[1][round(edit['suffix_start']*RATE):].copy()
    fade=round(.012*RATE)
    first[-fade:]*=np.linspace(1,0,fade)
    second[:fade]*=np.linspace(0,1,fade)
    pcm(output,np.r_[first,second])
    save(output.with_suffix('.source.json'),dict(text=content,profile=speaker['id'],name=speaker['name'],
         studio='cosyvoice-cli',engine=speaker['engine'],identity=identity,
         sha256=hashlib.sha256(output.read_bytes()).hexdigest(),edit=edit))


def choose(code,index,lines,speaker,cadence,folder,stage,review=None):
    content=''.join(lines)
    from contextlib import ExitStack
    from render import Speech
    with ExitStack() as stack:
        identity = Speech(stack).voice_identity(speaker['name'])
    take(code,index,content,seed=6432+index,folder=folder,speaker=speaker)
    if review and 'seed' in review:
        take(code,index,content,name=Path(review['name']).stem,seed=review['seed'],folder=folder,speaker=speaker,
             spoken_text=review.get('spoken_text'))
    if review and 'pickup' in review:
        prepare_pickup(code,index,content,speaker,folder,review)
    for suffix,seed in ((None,0),('b',7681+index),('c',14737+index),('d',3221+index)):
        if suffix:
            take(code,index,content,name=f'p{index}{suffix}',seed=seed,folder=folder,speaker=speaker)
        candidates=[]
        for f in sorted(folder.glob(f'p{index}*.wav')):
            meta=f.with_suffix('.source.json')
            if not re.fullmatch(fr'p{index}[a-z]?',f.stem) or not meta.exists():
                continue
            source=load(meta)
            if (source.get('text') == content and source.get('profile') == speaker['id']
                    and source.get('name') == speaker['name'] and source.get('identity') == identity
                    and source.get('sha256') == hashlib.sha256(f.read_bytes()).hexdigest()
                    and source.get('engine') == speaker['engine']):
                candidates.append(f)
        asr_many(candidates)
        choices=[]
        for f in candidates:
            score,marks,offsets,diffs,heard=locate(lines,trace(f))
            exact=sum(a==b for a,b in zip(clean(content),clean(heard)))
            intervals=np.diff(marks)
            excess=float(np.sum(np.maximum(intervals-1.12,0)**2))
            deviation=abs(float(np.mean(np.minimum(intervals,.36)))-cadence) if len(intervals) else 1.
            choices.append((score,exact,f,marks,offsets,diffs,heard,excess,deviation))
        picked=max(choices,key=lambda row:(row[0],-row[7],-row[8],row[1]))
        if review:
            confirmed=stage/review['transcript']
            approved=next((o for o in choices if o[2].name==review['name']),None)
            if (approved and confirmed.is_file() and review['checked_word'] in confirmed.read_text('utf-8-sig')
                    and hashlib.sha256(approved[2].read_bytes()).hexdigest()==review['sha256']):
                picked=approved
                break
        if picked[0]>=.998:
            break
        print('Speech check',code,index,round(picked[0],3),picked[5],flush=True)
    score,_,file,marks,offsets,diffs,heard,_,_=picked
    if score<.96:
        raise ValueError(f'{code} block {index+1}: review {file.name}: {diffs}, {heard}')
    return file,marks,offsets,dict(file=file.name,profile=speaker['id'],name=speaker['name'],
                                  sha256=hashlib.sha256(file.read_bytes()).hexdigest(),
                                  reference=content,heard=heard,score=round(score,4),differences=diffs)


def punctuation(blocks):
    pos=0
    breaks={}
    for block in blocks:
        for ch in ''.join(block):
            if ch.isalnum():
                pos+=1
            elif ch in '。！？?!':
                breaks[pos]='sentence'
            elif ch in '，、；：,;:' and pos not in breaks:
                breaks[pos]='clause'
    return breaks


def quiet_spans(audio,onsets):
    step=RATE//100
    samples=audio[:len(audio)//step*step].reshape(-1,step)
    level=np.sqrt(np.mean(samples*samples,axis=1))
    quiet=level<.004
    # Some takes contain audible room tone above the absolute silence floor.
    # Use the recognizer's neighboring syllables to examine those spaces.
    for a,b in zip(onsets,onsets[1:]):
        if b-a<.65:
            continue
        lo,hi=max(0,round((a+.11)*100)),min(len(level),round((b-.045)*100))
        region=level[lo:hi]
        if len(region)<15:
            continue
        floor=max(.006,min(.024,2.3*float(np.percentile(region,35))))
        low=median_filter(region,size=3)<floor
        quiet[lo:hi]|=binary_closing(low,structure=np.ones(3,dtype=bool))
    return np.flatnonzero(np.diff(np.r_[False,quiet,False])).reshape(-1,2),len(quiet)


def edit_breaths(audio,onsets,breaks,text,voice,target_seconds=None):
    """Work only inside audible quiet. Assign extra reading time at punctuation."""
    rate=voice['tempo']
    policy=voice['pause_review']
    step=RATE//100
    spans,nlevels=quiet_spans(audio,onsets)
    edits=[]
    for a,b in spans:
        if not a or b==nlevels or b-a<7:
            continue
        position=int(np.searchsorted(onsets,(a+b)/200))
        kind=breaks.get(position,'within_phrase')
        duration=(b-a)/100/rate
        base=policy['targets'][kind] if duration>policy['limits'][kind] else duration
        if kind=='sentence':
            desirable=.88 if text[max(0,position-2):position] not in ('吗能','？能') else .32
        elif kind=='clause':
            desirable=.49 if text[max(0,position-1):position]!='行' else .29
        else:
            desirable=base
        edits.append((a*step,b*step,base,max(0.,desirable-base)))
    initial=len(audio)/RATE/rate + sum(base-(b-a)/RATE/rate for a,b,base,_ in edits)
    room=sum(e[3] for e in edits)
    use=0.
    if target_seconds is not None and room and policy.get('extend_to_target',False):
        use=min(1.,max(0.,(target_seconds-initial)/room))
    pieces=[]; cursor=0; cuts=[]
    audio=audio.copy()
    for a,b,base,extra in edits:
        diff=round((base+extra*use)*rate*RATE)-(b-a)
        if abs(diff)<RATE*.016:
            continue
        mid=(a+b)//2
        if diff>0:
            lo=hi=mid
        else:
            lo=mid-(-diff)//2
            hi=lo-diff
        fade=min(round(.008*RATE),lo-cursor,len(audio)-hi)
        if fade>0:
            audio[lo-fade:lo]*=np.linspace(1,0,fade)
            audio[hi:hi+fade]*=np.linspace(0,1,fade)
        pieces.append(audio[cursor:lo].copy())
        gap=max(0,diff)
        if gap:
            pieces.append(np.zeros(gap))
        cuts.append((lo/RATE,hi/RATE,gap/RATE))
        cursor=hi
    pieces.append(audio[cursor:].copy())
    def mapped(seconds):
        return (seconds+sum(add*(seconds>=hi)-np.clip(seconds-lo,0,hi-lo) for lo,hi,add in cuts))/rate
    return np.concatenate(pieces),mapped,cuts


def make(code,stage,rules,*,takes_folder=None):
    data=FILMS[code]; voice=dict(rules['voice'], tempo=1.0); rate=1.0  # Speech.record has applied the registered tempo
    if not voice['keep_pitch'] or rate<=0:
        raise ValueError('The narration requires pitch-preserving tempo processing')
    blocks=data['blocks']
    recipes=load(ROOT/rules['new_production']['recipes'])
    if takes_folder is None:
        takes_folder=stage/'takes'
    engine=voice['engine']
    reviewed={}
    speaker=dict(id=voice['project_profile_id'],name=voice['profile_name'],engine=engine)
    cadence=.20  # generic sentence selection target; never derived from historical audio
    parts=[np.zeros(round(.27*RATE))]
    cursor=len(parts[0])
    words=[]; phrase_sizes=[]; reading=[]; block_starts=[]
    for i,lines in enumerate(blocks):
        file,marks,offsets,record=choose(code,i,lines,speaker,cadence,takes_folder,stage,reviewed.get(str(i)))
        x,left,right=leveled(read(file))
        part=x[left:right].copy()
        fade=round(.007*RATE)
        part[:fade]*=np.linspace(0,1,fade)
        part[-fade:]*=np.linspace(1,0,fade)
        block_starts.append(cursor/RATE)
        words.extend((cursor-left)/RATE+marks)
        phrase_sizes.extend(np.diff(offsets))
        reading.append(record)
        parts.append(part);cursor+=len(part)
        pad=round((.78 if i==len(blocks)-1 else .48)*RATE)
        parts.append(np.zeros(pad));cursor+=pad
    raw=np.concatenate(parts)
    word_times=np.maximum.accumulate(np.asarray(words))
    breaks=punctuation(blocks)
    text=clean(''.join(s for b in blocks for s in b))
    adjusted,at,edits=edit_breaths(raw,word_times,breaks,text,voice,data['seconds'])
    paced=adjusted
    if rate!=1.0:
        result=subprocess.run([FF,'-v','error','-nostdin','-f','f32le','-ar',str(RATE),'-ac','1','-i','pipe:0',
              '-af',f'atempo={rate:g}','-f','f32le','-ar',str(RATE),'-ac','1','-'],
              input=adjusted.astype('<f4').tobytes(),capture_output=True,check=True)
        paced=np.frombuffer(result.stdout,'<f4').astype(float)
    measured=len(adjusted)/len(paced)
    before,after=pitch_hz(adjusted),pitch_hz(paced)
    if abs(measured-rate)>.004 or abs(12*np.log2(after/before))>.55:
        raise ValueError(f'{code}: tempo or pitch changed unexpectedly ({measured:.4f}, {before:.1f}, {after:.1f})')
    nframes=round(len(paced)*FPS/RATE)
    n=nframes*(RATE//FPS)
    paced=np.pad(paced,(0,max(0,n-len(paced))))[:n]
    pcm(stage/'narration.wav',paced)
    paced_words=np.asarray([at(t) for t in word_times])
    block_edges=[0.,*[at(t) for t in block_starts[1:]],n/RATE]
    checks=stage/'aligned';checks.mkdir(exist_ok=True)
    files=[]
    for i,(a,b) in enumerate(zip(block_edges,block_edges[1:])):
        file=checks/f'p{i}.wav'
        pcm(file,paced[round(a*RATE):round(b*RATE)])
        files.append(file)
    asr_many(files)
    pos=0; cross=[]
    for i,(lines,file,base) in enumerate(zip(blocks,files,block_edges)):
        score,local,offsets,diffs,heard=locate(lines,trace(file))
        size=int(sum(len(clean(s)) for s in lines))
        expected=paced_words[pos:pos+size]
        if score>=.94:
            observed=base+local
            near=np.abs(observed-expected)<.24
            paced_words[pos:pos+size]=np.where(near,.65*observed+.35*expected,expected)
        cross.append(dict(block=i,score=round(score,4),heard=heard,differences=diffs))
        pos+=size
    paced_words=np.maximum.accumulate(paced_words)
    pauses=inspect_pauses(paced,paced_words,breaks,text,voice['pause_review'])
    if any(g['seconds']>g['limit_seconds']+.07 for g in pauses):
        raise ValueError(f'{code}: inspect remaining narration pauses {pauses}')
    starts=[0]+[round((paced_words[i]-.075)*FPS) for i in np.cumsum(phrase_sizes)[:-1]]+[nframes]
    if starts!=sorted(set(starts)):
        raise ValueError(f'{code}: subtitle event is out of sequence')
    cards=[dict(id=i,text=s,first=a,last=b,hook=(i==0))
           for i,(s,a,b) in enumerate(zip(display_captions([l for block in blocks for l in block]),starts,starts[1:]))]
    save(stage/'voice-check.json',dict(profile=voice['project_profile_id'],name=voice['profile_name'],
         source_takes=reading,final_blocks=cross,requested_tempo=rate,measured_tempo=round(measured,5),
         pitch_before=round(before,2),pitch_after=round(after,2),edited_pauses=edits,verified_pauses=pauses,
         word_times=paced_words.tolist(),seconds=n/RATE))
    save(stage/'cues.json',cards)
    print('Voice ready',code,n/RATE,'seconds',len(cards),'captions',flush=True)
    return cards
