import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy.io import wavfile

from brief import FILMS, LIB, PUBLIC, ROOT, plain
from graphics import font
from media_index import FF,probe,sample

def fullframe(movie,t):
    args=[FF,'-v','error','-nostdin','-ss',str(t),'-threads','2','-i',str(movie),'-frames:v','1',
          '-pix_fmt','rgb24','-threads','1','-f','rawvideo','-']
    return np.frombuffer(subprocess.check_output(args),np.uint8).reshape(1920,1080,3)

def check(code):
    spec=FILMS[code]; f=ROOT/code; movie=PUBLIC/(code+'-'+spec['name']+'.mp4')
    load=lambda n:json.loads((f/n).read_text('utf8'))
    cues=load('cues.json'); rows=load('cutplan.json'); mix=load('mix-check.json')
    assert [x['text'] for x in cues]==[plain(t) for block in spec['blocks'] for t in block]
    assert all(Path(s['source']).is_file() and Path(s['source']).resolve().is_relative_to(LIB.resolve()) for s in rows)
    assert Path(mix['track']).is_file()  # 归档复现：核对本片凭证记录的音轨
    # Historical verification is pinned to the recorded review ledger and
    # its source metadata; active voice registration governs new recordings.
    reviewed=load('voice-check.json')
    assert reviewed
    first=load(Path(reviewed[0]['file']).stem+'.source.json')
    selected={'project_profile_id':first['profile'], 'engine':first['engine']}
    for q in reviewed:
        s=load(Path(q['file']).stem+'.source.json')
        assert s['profile']==q['profile']==selected['project_profile_id'] and s['engine']==selected['engine']
        assert s['text']==q['reference']
    metadata=probe(movie)
    v,a=[next(s for s in metadata['streams'] if s['codec_type']==k) for k in ('video','audio')]
    assert (v['width'],v['height'],int(v['nb_frames']),a['channels'])==(1080,1920,spec['seconds']*25,2)
    assert abs(float(v['duration'])-float(a['duration']))<.04
    music=np.frombuffer(subprocess.check_output([FF,'-nostdin','-v','error','-i',str(movie),'-map','0:a:0',
                        '-ar','48000','-ac','2','-f','f32le','-']),'<f4').reshape(-1,2)
    sr,source=wavfile.read(f/'mix.wav')
    n=min(len(source),len(music)); assert sr==48000 and abs(len(source)-len(music))<1024
    correlation=float(np.corrcoef(music[:n:4,0],source[:n:4,0])[0,1])
    assert correlation>.989
    px=[]; cols=5; tile=(180,320)
    sheet=Image.new('RGB',(cols*(tile[0]+4),((len(cues)+cols-1)//cols)*(tile[1]+21)),(35,36,35))
    draws=ImageDraw.Draw(sheet)
    for i,c in enumerate(cues):
        middle=round((c['voice_start']+c['voice_end'])/2,3)
        middle=max(c['start']+.14,min(c['end']-.12,middle))
        actual=fullframe(movie,middle)
        ref=np.asarray(Image.open(f/'graphics'/f'g{i:02}.png').convert('RGBA'))
        lower=1180 if i==0 else 1420
        strong=(ref[lower:1620,:,3]>249)&(ref[lower:1620,:,:3].min(axis=2)>102)
        assert strong.sum()>300
        delta=np.abs(actual[lower:1620].astype(int)-ref[lower:1620,:,:3].astype(int)).mean(axis=2)
        pct=float((delta[strong]<39).mean())
        if pct<.86: raise ValueError(f'{code} subtitle {i} is missing at {middle}s: {pct:.3f}')
        px.append(round(pct,3))
        pic=Image.fromarray(actual).resize(tile,Image.Resampling.LANCZOS)
        x=(i%cols)*(tile[0]+4);y=(i//cols)*(tile[1]+21)
        sheet.paste(pic,(x,y));draws.text((x+3,y+tile[1]+1),f'{i:02d}    {middle:.1f}s',fill='white')
    sheet.save(f/'contact.jpg',quality=93)
    stats=dict(duration=float(v['duration']),seconds=spec['seconds'],captions=len(cues),shots=len(rows),bytes=movie.stat().st_size,
               aac_correlation=round(correlation,5),caption_pixels=px,lufs=mix['loudness']['input_i'],
               bgm_file=Path(mix['track']).name,reference_profile=selected['project_profile_id'])
    (f/'verified.json').write_text(json.dumps(stats,ensure_ascii=False,indent=2),'utf8')
    print('Final',code,stats['duration'],stats['shots'],stats['captions'],min(px),stats['aac_correlation'],flush=True)

if __name__=='__main__':
    for code in (sys.argv[1:] or FILMS):check(code)
