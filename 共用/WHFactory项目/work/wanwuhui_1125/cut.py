import hashlib
import json
import math
import os
import subprocess
from functools import lru_cache
from pathlib import Path

import numpy as np

from brief import FILMS, LIB, PUBLIC, ROOT
from media_index import FF,asset,probe,sample
from shots import SHOTS

FPS=25
PADDED={'3701bf6b18e7','e128d58bcb23','business:0','business:8','business:11'}

def even(n):return 2*int(n//2)

@lru_cache(maxsize=80)
def info(key):
    src=asset(key)
    if not src.resolve().is_relative_to(LIB.resolve()): raise ValueError(f'Outside archive: {src}')
    meta=probe(src)
    v=next(s for s in meta['streams'] if s['codec_type']=='video')
    w,h=v['width'],v['height']
    if any(abs(int(s.get('rotation',0)))%180==90 for s in v.get('side_data_list',[])):w,h=h,w
    dur=float(v.get('duration') or meta['format']['duration'])
    area=(0,0,even(w),even(h))
    if key in PADDED:
        edges=[]
        for t in (max(.12,dur*.18),dur*.62):
            im=np.asarray(sample(src,t,'scale=180:-2'))
            rows=np.percentile(np.max(im,axis=2),86,axis=1)
            valid=np.flatnonzero(rows>21)
            edges.append((valid[0]/len(rows), (valid[-1]+1)/len(rows)))
        a,b=np.median(edges,axis=0)
        if a>.06 or b<.94:
            top=even(round(a*h)+4); end=even(round(b*h)-4)
            area=(0,top,even(w),end-top)
    return src,dur,area,v.get('color_transfer','')

def rect(area, ar, fx, fy, zoom=1):
    left,top,w,h=area
    cw=max(4,even(min(w,h*ar)/zoom));ch=max(4,even(cw/ar))
    ch=min(ch,h); cw=min(cw,w)
    x=even(np.clip(fx*w-cw/2,0,w-cw)); y=even(np.clip(fy*h-ch/2,0,h-ch))
    return f'crop={cw}:{ch}:{left+x}:{top+y}'

def run(args, log):
    with log.open('wb') as sink:
        result=subprocess.run(args,stdout=sink,stderr=subprocess.STDOUT)
    if result.returncode:
        raise RuntimeError(log.read_text('utf8',errors='replace')[-2300:])

def validate_source_ranges(rows):
    """Do not replay overlapping source intervals within one finished film."""
    seen = {}
    for row in rows:
        key = row.get('original_sha256') or row.get('key')
        if not key:
            raise ValueError('缺少原片身份，无法核验重复镜头')
        start = float(row.get('original_offset', 0)) + float(row['trim'])
        end = start + float(row['motion'])
        for old_start, old_end in seen.get(key, []):
            if min(end, old_end) - max(start, old_start) > .02:
                raise ValueError(f'同片原素材时间重复: {key} {start:.2f}–{end:.2f}秒')
        seen.setdefault(key, []).append((start, end))


def plan(code):
    film=FILMS[code]
    cues=json.loads((ROOT/code/'cues.json').read_text('utf8'))
    frames=film['seconds']*FPS
    starts=[round(c['start']*FPS) for c in cues]+[frames]
    cuts=SHOTS[code]
    positions=[round((cues[s[0]]['start']+s[1])*FPS) for s in cuts]+[frames]
    assert positions==sorted(set(positions)) and positions[0]==0
    rows=[]
    for i,(cue,off,key,preferred,mode,x,y,zoom) in enumerate(cuts):
        begin,end=positions[i:i+2]; n=end-begin; length=n/FPS
        src,dur,area,transfer=info(key)
        usable=dur-.07
        trim=min(preferred,max(0,usable-.97*length))
        movement=min(usable-trim,length)
        if movement/length<.69: raise ValueError(f'Short source {code}/{i} {key} requests {length:.2f}s from {movement:.2f}s')
        cards=[(j,min(starts[j+1],end)-max(starts[j],begin)) for j in range(len(cues)) if starts[j]<end and starts[j+1]>begin]
        assert sum(t for _,t in cards)==n
        rows.append(dict(id=i,key=key,source=str(src),frames=n,first=begin,last=end,
                         trim=round(trim,4),motion=round(movement,4),stretch=round(length/movement,7),
                         area=area,transfer=transfer,mode=mode,fx=x,fy=y,zoom=zoom,cards=cards))
    validate_source_ranges(rows)
    return rows

def graph(row):
    area=row['area'];x=row['fx'];y=row['fy']
    pts=f"setpts={row['stretch']:.7f}*(PTS-STARTPTS),fps={FPS}"
    tone=''
    if row['transfer'] in ('arib-std-b67','smpte2084'):
        tone='zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=mobius:desat=1.5,zscale=t=bt709:m=bt709:r=limited,'
        if 'hlg_highlight_peak' in row:
            peak=float(row['hlg_highlight_peak'])
            tone=(f'zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:peak={peak}:desat=1.5,'
                  'zscale=t=bt709:m=bt709:r=limited,format=yuv420p,')
    if row.get('footageFrame'):
        left,top,width,height=area
        cx,cy,cw,ch=row['footageFrame']['contentRect']
        bg=(f'[0:v]crop={width}:{height}:{left}:{top},{pts},{tone}'
            f'scale={cw}:{ch}:flags=lanczos,setsar=1,pad=1080:1920:{cx}:{cy}:color=0x172019[back];'
            '[2:v]format=rgba[frame];[back][frame]overlay=0:0:shortest=1,format=yuv420p')
    elif row['mode']=='crop_fit':
        left,top,width,height=area
        bg=(f'[0:v]crop={width}:{height}:{left}:{top},{pts},{tone}split=2[A][B];'
            '[A]scale=144:256:force_original_aspect_ratio=increase:flags=area,crop=144:256,gblur=sigma=11,'
            'eq=brightness=-0.095:saturation=0.70,scale=1080:1920:flags=bilinear,setsar=1[back];'
            '[B]scale=1032:860:force_original_aspect_ratio=decrease:flags=lanczos,'
            'pad=iw+4:ih+4:2:2:color=0xd3ccba,setsar=1[front];'
            '[back][front]overlay=(W-w)/2:(H-h)/2:shortest=1,format=yuv420p')
    elif row['mode']=='fill':
        bg=f"[0:v]{rect(area,9/16,x,y,row['zoom'])},{pts},{tone}scale=1080:1920:flags=bicubic,setsar=1,format=yuv420p"
    else:
        outer=rect(area,9/16,x,y)
        middle=rect(area,1032/860,x,y)
        bg=(f"[0:v]{pts},split=2[A][B];[A]{outer},scale=144:256:flags=area,gblur=sigma=11,"
            "eq=brightness=-0.095:saturation=0.70,scale=1080:1920:flags=bilinear,setsar=1[back];"
            f"[B]{middle},scale=1032:860:flags=lanczos,pad=1036:864:2:2:color=0xd3ccba,setsar=1[front];"
            "[back][front]overlay=22:447:shortest=1,format=yuv420p")
    return (bg+',tpad=stop_mode=clone:stop_duration=0.16[bg];'
            '[1:v]format=rgba,fps=25,tpad=stop_mode=clone:stop_duration=0.18[ink];'
            '[bg][ink]overlay=0:0:format=yuv420:eof_action=repeat,setsar=1[out]')

def render_shot(folder,row):
    stage=folder/'cuts'; stage.mkdir(exist_ok=True)
    ix=row['id']; clip=stage/f'cut{ix:02}.mp4'; sign=stage/f'cut{ix:02}.sha'
    artwork=folder/'graphics'
    ink=hashlib.sha256()
    for card,_ in row['cards']:ink.update((artwork/f'g{card:02}.png').read_bytes())
    signature=hashlib.sha256((json.dumps(row,sort_keys=True)+graph(row)+ink.hexdigest()+'encoder-2').encode()).hexdigest()
    if clip.is_file() and sign.is_file() and sign.read_text()==signature:return clip
    frames=stage/f'overlay{ix:02}.ffconcat'
    lines=['ffconcat version 1.0']
    for card,n in row['cards']:
        lines.extend([f"file '../graphics/g{card:02}.png'",f'duration {n/FPS:.4f}'])
    lines.append(f"file '../graphics/g{row['cards'][-1][0]:02}.png'")
    frames.write_text('\n'.join(lines)+'\n','ascii')
    args=[FF,'-hide_banner','-v','warning','-nostdin','-y','-filter_complex_threads','2',
          '-ss',str(row['trim']),'-t',str(row['motion']+.04),'-threads','2','-i',row['source'],
          '-f','concat','-safe','0','-threads','1','-i',str(frames),*(['-loop','1','-i',row['frame_overlay']] if row.get('footageFrame') else []),'-filter_complex',graph(row),'-map','[out]','-an',
          '-frames:v',str(row['frames']),'-map_metadata','-1','-c:v','libx264','-threads','2','-preset','veryfast','-crf','18.8',
          '-g','50','-bf','0','-sc_threshold','0','-pix_fmt','yuv420p','-color_primaries','bt709','-color_trc','bt709',
          '-colorspace','bt709','-video_track_timescale','25000',str(clip)]
    run(args,stage/f'cut{ix:02}.log')
    v=next(x for x in probe(clip)['streams'] if x['codec_type']=='video')
    if int(v['nb_frames'])!=row['frames']:raise ValueError(f'Frame count {clip}: {v["nb_frames"]} != {row["frames"]}')
    sign.write_text(signature)
    return clip

def build(code):
    f=ROOT/code; rows=plan(code)
    (f/'cutplan.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),'utf8')
    print('Timeline',code,[(r['key'],r['frames']/25) for r in rows],flush=True)
    clips=[]
    for row in rows:
        clip=render_shot(f,row);clips.append(clip)
        print('Encoded',code,row['id'],flush=True)
    concat=f/'shots.ffconcat'
    concat.write_text('ffconcat version 1.0\n'+''.join(f"file 'cuts/{p.name}'\n" for p in clips),'ascii')
    name=code+'-'+FILMS[code]['name']+'.mp4'
    PUBLIC.mkdir(exist_ok=True,parents=True)
    temp=f/'verification.mp4'
    run([FF,'-v','error','-nostdin','-y','-f','concat','-safe','0','-i',str(concat),'-i',str(f/'mix.wav'),
         '-map','0:v:0','-map','1:a:0','-c:v','copy','-c:a','aac','-b:a','192k','-ar','48000','-ac','2',
         '-metadata','title='+FILMS[code]['name'],'-movflags','+faststart',str(temp)],f/'export.log')
    streams=probe(temp)['streams']
    v=next(s for s in streams if s['codec_type']=='video');a=next(s for s in streams if s['codec_type']=='audio')
    assert (v['width'],v['height'],v['codec_name'],a['codec_name'],a['channels'])==(1080,1920,'h264','aac',2)
    assert int(v['nb_frames'])==FILMS[code]['seconds']*FPS
    assert abs(float(v['duration'])-float(a['duration']))<.045
    run([FF,'-v','error','-xerror','-nostdin','-threads','2','-i',str(temp),'-map','0:v','-map','0:a','-f','null','-'],f/'decode.log')
    final=PUBLIC/name
    os.replace(temp,final)
    print('Exported',code,final,round(final.stat().st_size/1e6,1),'MB',flush=True)

if __name__=='__main__':
    from produce_final import main
    main()
