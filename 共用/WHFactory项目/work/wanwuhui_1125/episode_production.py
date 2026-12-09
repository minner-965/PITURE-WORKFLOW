"""Production entry for new factory films with a timed VoiceStudio reading."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile

import numpy as np
from PIL import Image, ImageDraw

from brief import FILMS, PUBLIC, ROOT
from cut import FPS, render_shot, run
from episode_graphics import prepare
from episode_voice import make, punctuation, quiet_spans
from fresh_cut import shots_from_library
from fresh_library import write_json
from media_index import FF, probe
from produce_final import read_frames
from promo.remix import ffread, foreground_curve
from promo_balance import read_wav, rms, master_stems
from single_line import load
from sound import RATE, analyse, clean, pcm
from voice_tempo import inspect_pauses


def bookend(code,spoken,reference=None):
    # The two successive states of the reading card only appear after the last
    # sentence. The bed continues through the card at its original tempo.
    voice_end=spoken[-1]['last']
    end=min(FILMS[code]['seconds']*FPS,voice_end+7*FPS)
    if end-voice_end<FPS*2:
        end=voice_end+2*FPS
    switch=voice_end+round((end-voice_end)*.36)
    if reference is not None:
        first_capacity,last_capacity=reference['capacity']
        original_switch,original_end=reference['switch'],reference['end']
        earliest=max(voice_end+FPS,original_end-last_capacity)
        latest=min(voice_end+first_capacity,original_end-FPS)
        original_tail=original_end-reference['voice_end']
        if earliest<=latest and original_end-voice_end<=original_tail+2*FPS:
            switch,end=max(earliest,min(original_switch,latest)),original_end
    return [*spoken,
            dict(id=len(spoken),first=voice_end,last=switch,closing=1),
            dict(id=len(spoken)+1,first=switch,last=end,closing=2)]


def plan(recipe,library,cards,*,locked_history=None):
    def at(cue):
        if cue=='end':return cards[-2]['first']
        if cue=='end2':return cards[-1]['first']
        i=int(cue);c=cards[i]
        return c['first']+round((cue-i)*(c['last']-c['first']))

    starts=[at(s[0]) for s in recipe['shots']]+[cards[-1]['last']]
    shots=[]
    for spec,a,b in zip(recipe['shots'],starts,starts[1:]):
        cue,key,preferred,*options=spec
        media=next((m for m in library['media'] if m['sha256'].startswith(key)),None)
        if media is None:raise ValueError(f'Missing current source {key}')
        length=(b-a)/FPS
        usable=media['duration']-length
        if usable<-.002:
            raise ValueError(f'Cue {cue}: {Path(media["path"]).name} needs {length:.2f}s, has {media["duration"]:.2f}s')
        first=min(preferred,max(0,usable-.04))
        shots.append(dict(frame=a,asset=key,**{'in':round(first,3)},focus=[options[0] if options else .5,.5],
                          padded=(len(options)>1 and options[1]),content=Path(media['path']).stem))
    rows=shots_from_library(dict(shots=shots,end_frame=starts[-1],hlg_highlight_peak=40),library,cards,
                            locked_history=locked_history is not None)
    if locked_history is not None:
        if len(rows)!=len(locked_history) or any(
            a['key']!=b['key'] or a['first']!=b['first'] or a['last']!=b['last'] or abs(a['trim']-b['trim'])>.002 or abs(a['motion']-b['motion'])>.002
            for a,b in zip(rows,locked_history)):
            raise ValueError('历史复现镜头、时间或帧不符原锁定计划')
    return rows


def mix(stage,recipe,library,rules,frames, effects_request=None):
    source=next(Path(m['path']) for m in library['media'] if m['kind']=='audio' and
                Path(m['path']).name==recipe['music'])
    n=frames*(RATE//FPS)
    original=read_wav(stage/'narration.wav')
    speech=np.pad(original,(0,n-len(original)))
    level=float(analyse(stage/'narration.wav')['input_i'])
    actor=speech*10**((-13.1-level)/20)
    eq=('highpass=f=65,equalizer=f=125:t=q:w=.8:g=-1.2,equalizer=f=2300:t=q:w=.9:g=-2.5,'
        'acompressor=threshold=.21:ratio=1.45:attack=22:release=180')
    buf=subprocess.check_output([FF,'-nostdin','-v','error','-ss',str(recipe['music_in']),'-i',str(source),
        '-map','0:a:0','-af',eq,'-ar',str(RATE),'-ac','2','-f','f32le','-'])
    bed=np.frombuffer(buf,'<f4').reshape(-1,2)[:n].astype(float)
    if len(bed) < RATE * 2:
        raise ValueError(f'Music too short to loop: {source.name}')
    # Equal-power overlap avoids a hard discontinuity at loop boundaries.
    if len(bed) < n:
        overlap = min(RATE, len(bed)//4)
        fade = np.linspace(0, np.pi/2, overlap)[:, None]
        loop = bed.copy()
        while len(loop) < n:
            joined = loop[-overlap:]*np.cos(fade) + bed[:overlap]*np.sin(fade)
            loop = np.concatenate((loop[:-overlap], joined, bed[overlap:]))
        bed = loop[:n]

    envelope=foreground_curve(speech);active=envelope>.65
    if not active.any(): raise ValueError('人声有效区间为空')
    gain=10**(-5.35*envelope/20)
    intro=round(.14*RATE);out=round(1.32*RATE)
    gain[:intro]*=np.sin(np.linspace(0,np.pi/2,intro))
    gain[-out:]*=np.sin(np.linspace(np.pi/2,0,out))**1.35
    bed*=gain[:,None]
    target=rules['music']['speaking_margin_target_db']
    if rms(bed[active])>1e-12:bed*=rms(actor[active])/(rms(bed[active])*10**(target/20))
    effects=None; effect_record=None
    if effects_request is True:
        from factory_effects import legacy_new_master
        result=legacy_new_master(stage,actor,bed,active,rules['music'],master_stems)
        result.update(narration_master=str(stage/'narration.wav'),narration_master_sha256=hashlib.file_digest(open(stage/'narration.wav','rb'),'sha256').hexdigest(),source=str(source),source_sha256=hashlib.file_digest(open(source,'rb'),'sha256').hexdigest(),start=recipe['music_in'],bpm=recipe['bpm'])
        return result
    if effects_request is not None:
        from factory_effects import make_effects
        effects,effect_record=make_effects(stage,effects_request,actor,effects_request.get('sound_effects_enabled',True))
        np.savez_compressed(stage/'effects-ab-input.npz',voice=actor,music=bed,talking=active,effects=effects)
    result=master_stems(stage,actor,bed,active,rules['music'],effects=effects)
    if effect_record is not None:result['sound_effects']=effect_record
    result.update(narration_master=str(stage/'narration.wav'),narration_master_sha256=hashlib.file_digest(open(stage/'narration.wav','rb'),'sha256').hexdigest(),source=str(source),source_sha256=hashlib.file_digest(open(source,'rb'),'sha256').hexdigest(),start=recipe['music_in'],bpm=recipe['bpm'])
    return result


def picture_check(stage,movie,cards,rows):
    spoken=[c for c in cards if not c.get('closing')]
    number=lambda c:(c['first']+c['last']-1)//2
    checks=sorted({*(n for c in cards for n in (c['first'],number(c),c['last']-1)),*(number(r) for r in rows)})
    frames=read_frames(movie,checks)
    scores=[]
    for card in cards:
        with Image.open(stage/'graphics'/f'g{card["id"]:02}.png') as im:
            art=np.asarray(im.resize((540,960),Image.Resampling.BOX),dtype=np.int16)
        if card.get('closing'):
            ink=(art[:,:,3]>251)&(art[:,:,:3].min(axis=2)<115)
            ink[:210]=False
        else:
            ink=(art[:,:,3]>251)&(art[:,:,:3].min(axis=2)>99)
            ink[:577]=False
        if ink.sum()<350:raise ValueError(f'Missing caption artwork {card["id"]}')
        for n in (card['first'],number(card),card['last']-1):
            delta=np.abs(frames[n][ink].astype(np.int16)-art[:,:,:3][ink]).mean(axis=1)
            match=float((delta<36).mean())
            if match<.92:
                raise ValueError(f'Frame {n}: wrong caption or diagram {card["id"]}: {match:.3f}')
            scores.append(match)
    sw,sh=136,242
    sheet=Image.new('RGB',(5*(sw+5),((len(cards)+4)//5)*(sh+20)),(30,38,36));draw=ImageDraw.Draw(sheet)
    for i,c in enumerate(cards):
        x,y=i%5*(sw+5),i//5*(sh+20)
        sheet.paste(Image.fromarray(frames[number(c)]).resize((sw,sh),Image.Resampling.LANCZOS),(x,y))
        draw.text((x+3,y+sh+2),f'{i+1:02d}   {number(c)/FPS:.1f}s',fill='white')
    sheet.save(stage/'phone-contact.jpg',quality=91)
    return dict(captions=len(spoken),min_caption_match=round(min(scores),4),
                caption_width_range=[min(c['width_fraction'] for c in spoken),max(c['width_fraction'] for c in spoken)])


def verify(code,stage,movie,cards,rows,rules):
    streams=probe(movie)['streams']
    v,a=[next(s for s in streams if s['codec_type']==kind) for kind in ('video','audio')]
    total=cards[-1]['last']
    if (v['codec_name'],v['width'],v['height'],v['r_frame_rate'],int(v['nb_frames']),
        a['codec_name'],a['channels'],a['sample_rate'])!=('h264',1080,1920,'25/1',total,'aac',2,'48000'):
        raise ValueError('Unexpected MP4 stream format')
    if any(abs(float(s['duration'])-total/FPS)>.025 or abs(float(s['start_time']))>.005 for s in (v,a)):
        raise ValueError('Audio and video do not share the same timeline')
    run([FF,'-nostdin','-v','error','-xerror','-threads','2','-i',str(movie),'-map','0:v:0','-map','0:a:0',
         '-f','null','-'],stage/'decode.log')
    spoken=[c for c in cards if not c.get('closing')]
    expected=clean(''.join(line for block in FILMS[code]['blocks'] for line in block))
    if clean(''.join(c['text'] for c in spoken))!=expected or any(c['rows']!=1 for c in spoken):
        raise ValueError('Script mismatch in exported subtitle timeline')
    margin=1080*rules['captions']['side_margin_fraction']-1
    if any(min(c['box'][0],1080-c['box'][2])<margin for c in spoken):
        raise ValueError('Subtitle passes the phone-safe side margin')
    checked=picture_check(stage,movie,cards,rows)
    master=read_wav(stage/'mix.wav');delivered=ffread(movie)
    n=min(len(master),len(delivered))
    if abs(len(delivered)-len(master))>1200:
        raise ValueError('Delivery audio length mismatch')
    correlation=min(float(np.corrcoef(master[:n:4,k],delivered[:n:4,k])[0,1]) for k in (0,1))
    bed=read_wav(stage/'music-master.wav')[:n]
    actor=read_wav(stage/'voice-master.wav')[:n]
    if (stage/'sound-effects.json').is_file():
        from factory_effects import verify_legacy_effects
        checked['sound_effects']=verify_legacy_effects(stage,delivered)
    effect=read_wav(stage/'effects-master.wav')[:n] if (stage/'sound-effects.json').is_file() else 0
    isolated=(delivered[:n]-bed-effect).mean(axis=1)
    voice_correlation=float(np.corrcoef(actor[::4],isolated[::4])[0,1])
    last=spoken[-1]
    tail=slice(last['first']*(RATE//FPS),last['last']*(RATE//FPS),4)
    tail_correlation=float(np.corrcoef(actor[tail],isolated[tail])[0,1])
    if not all(value>=.992 for value in (correlation,voice_correlation,tail_correlation)):
        raise ValueError('Encoded narration differs from the checked recording')
    loud=analyse(movie)
    if float(loud['input_tp'])>-.65 or not -16.8<float(loud['input_i'])<-10.8:
        raise ValueError(f'Check exported loudness and true peak: {loud}')
    performance=load(stage/'voice-check.json'); words=np.array(performance['word_times'])
    identity=(rules['voice']['project_profile_id'],rules['voice']['profile_name'])
    engine=rules['voice'].get('engine','moss-tts-nano')
    if (performance['profile'],performance['name'])!=identity:
        raise ValueError('The prepared narration uses another character')
    take_dir=stage/'takes' if (stage/'takes').is_dir() else ROOT/code
    for part in performance['source_takes']:
        source_meta=load((take_dir/part['file']).with_suffix('.source.json'))
        if (source_meta['profile'],source_meta['name'])!=identity:
            raise ValueError(f'Wrong VoiceStudio character in {part["file"]}')
        if source_meta.get('engine')!=engine or source_meta.get('studio','VoiceStudio') != ('cosyvoice-cli' if engine == 'cosyvoice-cli' else 'VoiceStudio'):
            raise ValueError(f'Unexpected VoiceStudio engine in {part["file"]}')
    breaks=punctuation(FILMS[code]['blocks']); policy=rules['voice']['pause_review']
    for i,space in enumerate(np.diff(words),1):
        kind=breaks.get(i,'within_phrase')
        if space>policy['limits'][kind]+.68:
            raise ValueError(f'{code}: inspect time between syllables at {expected[max(0,i-4):i+4]} ({space:.2f}s)')
    duration=round(performance['seconds']*RATE)
    gaps=inspect_pauses(isolated[:duration],words,breaks,expected,policy)
    spans,nlevels=quiet_spans(isolated[:duration],words)
    for lo,hi in spans:
        if lo==0 or hi==nlevels or hi-lo<policy['inspect_from_seconds']*100:continue
        pos=int(np.searchsorted(words,(lo+hi)/200))
        if pos==0 or pos==len(words):continue
        kind=breaks.get(pos,'within_phrase')
        if (hi-lo)/100>policy['limits'][kind]+.08:
            raise ValueError(f'{code}: recheck pause {(lo/100,hi/100)} at {expected[max(0,pos-4):pos+4]}')
    return dict(**checked,frames=total,seconds=total/FPS,unique_shots=len({r['key'] for r in rows}),
            voice=performance['name'],profile=performance['profile'],studio='VoiceStudio',engine=engine,
            tempo=performance['measured_tempo'],aac_correlation=round(correlation,6),
            voice_correlation=round(voice_correlation,6),last_line_correlation=round(tail_correlation,6),
            true_peak_dbtp=float(loud['input_tp']),
            integrated_lufs=float(loud['input_i']),longest_internal_pause=max((g['seconds'] for g in gaps),default=0))


def build(code,rules,library,prepared=False,*,voice_name=None):
    base=ROOT/'new'/code
    stage=base
    if not prepared and rules['voice'].get('engine') == 'cosyvoice-cli':
        stage=base/'voices'/rules['voice']['project_profile_id']/rules['voice']['engine']
    takes_folder=None
    reference=None
    recipe=load(ROOT/rules['new_production']['recipes'])[code]
    output_folder=rules['new_production']['output_folder']
    stem=f'{code}-{FILMS[code]["name"]}'
    if voice_name is not None and voice_name!=rules['voice']['profile_name']:
        selected=rules['voice']['additional_profiles'][voice_name]
        if selected.get('engine') != 'cosyvoice-cli':
            raise ValueError('音色必须来自当前登记')
        engine=selected['engine']
        rules=dict(rules,voice=dict(rules['voice'],profile_name=voice_name,
                                   project_profile_id=selected['id'],engine=engine,tempo=selected.get('tempo',rules['voice']['tempo'])))
        stage=base/'voices'/selected['id']
        if engine != 'moss-tts-nano':
            stage=stage/engine
        takes_folder=stage/'takes'
        output_folder=rules['new_production']['voice_preview_folder']
        stem+='-'+selected.get('export_label',voice_name)
        if (base/'layout.json').is_file():
            old_first,old_last=load(base/'layout.json')[-2:]
            capacities=[int(next(m['duration'] for m in library['media'] if m['sha256'].startswith(shot[1]))*FPS)
                        for shot in recipe['shots'][-2:]]
            reference=dict(voice_end=old_first['first'],switch=old_last['first'],end=old_last['last'],capacity=capacities)
    stage.mkdir(parents=True,exist_ok=True)
    spoken=load(stage/'cues.json') if prepared else make(code,stage,rules,takes_folder=takes_folder)
    cards=prepare(code,stage,bookend(code,spoken,reference),rules,library)
    rows=plan(recipe,library,cards)
    write_json(stage/'layout.json',cards);write_json(stage/'cutplan.json',rows)
    from factory_effects import prepare_new_music
    recipe,library,selection=prepare_new_music(stage,recipe,library,FILMS[code]['name'],f'factory:{code}:{stem}')
    balance=mix(stage,recipe,library,rules,cards[-1]['last'],effects_request=True)
    balance['music_selection']=selection
    with ThreadPoolExecutor(max_workers=2) as pool:
        clips=list(pool.map(lambda r:render_shot(stage,r),rows))
    concat=stage/'shots.ffconcat'
    concat.write_text('ffconcat version 1.0\n'+''.join(f"file 'cuts/{clip.name}'\n" for clip in clips),'ascii')
    movie=stage/'candidate.mp4'
    run([FF,'-nostdin','-v','error','-y','-f','concat','-safe','0','-i',str(concat),'-i',str(stage/'mix.wav'),
         '-map','0:v:0','-map','1:a:0','-c:v','copy','-c:a','aac','-b:a','224k','-ar','48000','-ac','2',
         '-metadata','title='+FILMS[code]['name'],'-movflags','+faststart',str(movie)],stage/'export.log')
    checked=verify(code,stage,movie,cards,rows,rules)
    destination=PUBLIC.parent/output_folder/f'{stem}.mp4'
    destination.parent.mkdir(parents=True,exist_ok=True)
    os.replace(movie,destination)
    write_json(stage/'delivery.json',dict(file=str(destination),bytes=destination.stat().st_size,
                   indexed_at=library['scanned_at'],music=balance,**checked))
    print('Delivered',code,destination,checked['seconds'],flush=True)
