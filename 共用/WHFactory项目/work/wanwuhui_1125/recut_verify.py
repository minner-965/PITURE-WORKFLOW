"""Verify the delivered picture, actual caption frames, and copied voice/music track."""
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from brief import FILMS
from cut import FPS, run
from media_index import FF, probe
from produce_final import read_frames
from promo.remix import ffread
from single_line import load
from sound import analyse, clean
from voice_tempo import verify_encoded_pauses


def check_picture(movie, source, stage, approved, cards, rows):
    midpoints=[(r['first']+r['last']-1)//2 for r in rows]
    numbered=sorted({*midpoints,*(c['first'] for c in cards),*(c['last']-1 for c in cards),
                     *((c['first']+c['last']-1)//2 for c in cards)})
    frames=read_frames(movie,numbered)
    old=read_frames(source,midpoints)
    matches=[]
    for card in cards:
        with Image.open(approved/'graphics'/f'g{card["id"]:02}.png') as image:
            ref=np.asarray(image.resize((540,960),Image.Resampling.BOX),dtype=np.int16)
        ink=(ref[:,:,3]>251)&(ref[:,:,:3].min(axis=2)>99)
        if ink.sum()<350:
            raise ValueError(f'Missing reference subtitle: {card["text"]}')
        for f in (card['first'],(card['first']+card['last']-1)//2,card['last']-1):
            delta=np.abs(frames[f][ink].astype(np.int16)-ref[:,:,:3][ink]).mean(axis=1)
            agree=float((delta<35).mean())
            if agree<.92:
                raise ValueError(f'Subtitle mismatch at {f/FPS:.2f}s: {card["text"]} ({agree:.3f})')
            matches.append(agree)
    thumb_w,thumb_h=150,267
    sheet=Image.new('RGB',(5*(thumb_w+4),((len(rows)+4)//5)*(thumb_h+23)),(31,36,35))
    label=ImageDraw.Draw(sheet)
    errors=[]
    for row,frame in zip(rows,midpoints):
        now=frames[frame]
        # Only the live-action subject area, clear of titles and spoken captions.
        errors.append(round(float(np.abs(now[220:558].astype(np.int16)-old[frame][220:558]).mean()),2))
        x=(row['id']%5)*(thumb_w+4)
        y=(row['id']//5)*(thumb_h+23)
        sheet.paste(Image.fromarray(now).resize((thumb_w,thumb_h),Image.Resampling.LANCZOS),(x,y))
        label.text((x+4,y+thumb_h+2),f'{row["id"]+1:02}   {frame/FPS:.2f} s',fill='white')
    if max(errors)<3:
        raise ValueError('Recheck the rendered picture against the new shot list')
    sheet.save(stage/'phone-contact.jpg',quality=90)
    return round(min(matches),4),errors


def verify(code,stage,approved,source,movie,recipe,cards,rows,rules):
    from fresh_cut import audio_digest
    streams=probe(movie)['streams']
    v,a=[next(s for s in streams if s['codec_type']==kind) for kind in ('video','audio')]
    total=recipe['end_frame']
    if (v['codec_name'],v['width'],v['height'],v['r_frame_rate'],int(v['nb_frames']),
        a['codec_name'],a['channels'],a['sample_rate'])!=('h264',1080,1920,'25/1',total,'aac',2,'48000'):
        raise ValueError('Unexpected delivery format or frame count')
    for stream in (v,a):
        if abs(float(stream['duration'])-total/FPS)>.022 or abs(float(stream['start_time']))>.005:
            raise ValueError('Exported audio and picture do not share the approved timeline')
    run([FF,'-v','error','-xerror','-nostdin','-threads','2','-i',str(movie),
         '-map','0:v:0','-map','0:a:0','-f','null','-'],stage/'decode.log')
    digest=audio_digest(movie)
    if digest!=recipe['approved_audio_sha256']:
        raise ValueError('The delivered audio differs from the approved master')
    source_text=''.join(''.join(block) for block in FILMS[code]['blocks'])
    if clean(source_text)!=clean(''.join(c['text'] for c in cards)):
        raise ValueError('Subtitles differ from the script')
    if any(c['rows']!=1 or min(c['box'][0],1080-c['box'][2])<1080*rules['captions']['side_margin_fraction']-1
           for c in cards):
        raise ValueError('A subtitle exceeds the phone-safe single line')
    if [(c['first'],c['last'],c['text']) for c in cards]!=[
        (p['first'],p['last'],p['text']) for p in load(approved/'phrases.json')]:
        raise ValueError('Caption timing differs from the approved read')
    match,changed=check_picture(movie,source,stage,approved,cards,rows)
    prior=load(approved/'delivery.json')
    if (approved/'narration.wav').is_file():
        pauses=verify_encoded_pauses(code,approved,ffread(movie),rules)
    else:
        # The encoded audio digest above matches the approved MP4 exactly.
        pauses=prior['exported_pause_check']
    loud=analyse(movie)
    return dict(frames=total,seconds=total/FPS,shots=len(rows),distinct_video_sources=len({r['key'] for r in rows}),
                captions=len(cards),minimum_caption_match=match,photo_differences_from_previous=changed,
                audio_sha256=digest,voice_tempo=prior['tempo']['requested_tempo'],exported_pause_check=pauses,
                music_source=Path(prior['mix']['music']).name,speaking_margin_db=prior['mix']['new_margin_db'],
                integrated_lufs=float(loud['input_i']),true_peak_dbtp=float(loud['input_tp']))
