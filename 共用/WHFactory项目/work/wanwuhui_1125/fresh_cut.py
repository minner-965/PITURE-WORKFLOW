"""Cut a new picture from the current library against an approved spoken timeline."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import subprocess

import numpy as np

from brief import FILMS, PUBLIC, ROOT
from cut import FPS, even, render_shot, run, validate_source_ranges
from fresh_library import write_json
from media_index import FF, sample
from recut_graphics import prepare
from single_line import load


def audio_digest(path):
    result=subprocess.check_output([FF,'-nostdin','-v','error','-i',str(path),'-map','0:a:0',
                                    '-c','copy','-f','hash','-hash','sha256','-'],text=True)
    return result.strip().split('=',1)[1].lower()


def active_area(media, shot, seconds):
    w,h=media['width'], media['height']
    if not shot.get('padded'):
        return [0,0,even(w),even(h)]
    bounds=[]
    for fraction in (.23,.73):
        im=np.asarray(sample(media['path'],shot['in']+fraction*seconds,'scale=180:-2'))
        level=np.percentile(im.max(axis=2),88,axis=1)
        rows=np.flatnonzero(level>22)
        if not len(rows):
            raise ValueError(f'No active picture: {media["path"]}')
        bounds.append([rows[0]/len(level),(rows[-1]+1)/len(level)])
    top,bottom=np.median(bounds,axis=0)
    start=even(round(top*h)+4) if top>.02 else 0
    end=even(round(bottom*h)-4) if bottom<.98 else even(h)
    return [0,start,even(w),end-start]


def shots_from_library(recipe, library, cards, *, locked_history=False):
    sources={}
    for media in library['media']:
        if media['kind']=='video':
            sources.setdefault(media['sha256'],media)
    shots=recipe['shots']
    edges=[s['frame'] for s in shots]+[recipe['end_frame']]
    if edges != sorted(set(edges)) or edges[0]!=0 or edges[-1]!=cards[-1]['last']:
        raise ValueError('The shot list must cover the approved timeline exactly')
    rows=[]
    for i,shot in enumerate(shots):
        matches=[digest for digest in sources if digest.startswith(shot['asset'])]
        if len(matches)!=1:
            raise ValueError(f'Choose a current, unique source for shot {i+1}: {shot["asset"]}')
        media=sources[matches[0]]
        start,end=edges[i:i+2]
        seconds=(end-start)/FPS
        motion=float(shot.get('motion', seconds))
        if motion <= 0 or motion/seconds < .69 or motion>seconds+.001:
            raise ValueError(f'Unsupported source speed for shot {i+1}')
        if shot['in']<0 or shot['in']+motion>media['duration']+.002:
            raise ValueError(f'Source too short for shot {i+1}: {media["relative"]}')
        ink=[(c['id'],min(c['last'],end)-max(c['first'],start))
             for c in cards if c['first']<end and c['last']>start]
        if sum(n for _,n in ink)!=end-start:
            raise ValueError(f'Incomplete subtitles for shot {i+1}')
        fx,fy=shot.get('focus',[.5,.5])
        row=dict(id=i,key=media['sha256'],source=media['path'],first=start,last=end,
                 frames=end-start,trim=shot['in'],motion=motion,stretch=seconds/motion,
                 area=shot.get('crop_area') or active_area(media,shot,seconds),transfer=media['transfer'],mode='crop_fit' if shot.get('crop_area') else 'fill',
                 fx=fx,fy=fy,zoom=1.,cards=ink,content=shot['content'])
        if media.get('original_sha256'):
            row['original_sha256'] = media['original_sha256']
            row['original_offset'] = float(media.get('original_offset', 0))
        if media['transfer']=='arib-std-b67' and 'hlg_highlight_peak' in recipe:
            row['hlg_highlight_peak']=recipe['hlg_highlight_peak']
        rows.append(row)
    if not locked_history:
        validate_source_ranges(rows)
    return rows


def build(code,rules,library,recipe_path):
    from recut_verify import verify
    recipe=load(recipe_path)
    if recipe['episode']!=code:
        raise ValueError(f'Wrong recipe for episode {code}')
    stage=recipe_path.parent
    approved=ROOT/recipe['approved_stage']
    last=load(approved/'delivery.json')
    source=Path(last['file'])
    import sys
    from contextlib import ExitStack
    sys.path.insert(0, 'F:/codex/矩阵制片/content')
    from render import Speech
    with ExitStack() as stack:
        identity=Speech(stack).voice_identity(rules['voice']['profile_name'])
    if last.get('voice_identity') != identity or last.get('voice_audio_sha256') != audio_digest(source):
        raise ValueError(f'{code}: 历史锁片缺少当前音色身份或音轨指纹，须重新录制后再制片')
    if (audio_digest(source)!=recipe['approved_audio_sha256']
            or last['tempo']['requested_tempo']!=recipe.get('approved_tempo',rules['voice']['tempo'])
            or last['mix']['voice']!=rules['voice']['profile_name']):
        raise ValueError('The selected performance differs from the approved voice or pace')
    cards=load(approved/'layout.json')
    rows=shots_from_library(recipe,library,cards)
    prepare(stage,approved,cards,recipe['illustrations'])
    write_json(stage/'cutplan.json',rows)
    def render(row):
        clip=render_shot(stage,row)
        print(f'{code}: shot {row["id"]+1}/{len(rows)} ready',flush=True)
        return clip
    with ThreadPoolExecutor(max_workers=2) as pool:
        clips=list(pool.map(render,rows))
    concat=stage/'shots.ffconcat'
    concat.write_text('ffconcat version 1.0\n'+''.join(f"file 'cuts/{clip.name}'\n" for clip in clips),'ascii')
    movie=stage/'candidate.mp4'
    run([FF,'-nostdin','-v','error','-y','-f','concat','-safe','0','-i',str(concat),'-i',str(source),
         '-map','0:v:0','-map','1:a:0','-c','copy','-map_metadata','-1','-metadata','title='+FILMS[code]['name'],
         '-movflags','+faststart',str(movie)],stage/'export.log')
    checked=verify(code,stage,approved,source,movie,recipe,cards,rows,rules)
    final=PUBLIC.parent/recipe['output_folder']/f'{code}-{FILMS[code]["name"]}-{recipe["output_suffix"]}.mp4'
    final.parent.mkdir(parents=True,exist_ok=True)
    os.replace(movie,final)
    write_json(stage/'delivery.json',dict(file=str(final),bytes=final.stat().st_size,
               approved_audio_source=str(source),indexed_at=library['scanned_at'],
               library_unique_counts=library['unique_counts'],**checked))
    print('Delivered',final,flush=True)
