"""Place real, mutually distinct excerpts from the film library on the article timeline."""
import hashlib
import json
import subprocess
import sys
import time
from html import escape
from pathlib import Path

from material import read
from studio_assets import ff, library, recent_checkpoints

WIDTH, HEIGHT = 904, 690


def panel(scene):
    label='<aside class="factory-label">'+escape(scene.get('plateLabel',''))+'</aside>'
    if scene.get('footageOnly'):
        return label
    rows=scene.get('readout') or [(scene['focus'],scene['note'])]
    body=''.join('<div class="readout-row"><dt>'+escape(a)+'</dt><dd>'+escape(b)+'</dd></div>' for a,b in rows)
    delayed=' style="visibility:hidden"' if scene.get('readoutAfter') else ''
    return '<div class="factory-panel"'+delayed+'><dl>'+body+'</dl></div>'+label


def clips(ep, timing):
    selection = ep/'实拍选段.json'
    if not selection.is_file():
        return []
    scope = ep.parent
    index = read(scope/'素材索引/library.json')
    others=set()
    sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'_kit'))
    from material_audit import fingerprints, close, source_group
    ledger=read(scope/'素材近期记录.json') if (scope/'素材近期记录.json').is_file() else {'episodes':[]}
    entries=[x for x in ledger.get('episodes',[]) if x.get('status')!='制作中' or time.time()-x.get('updated',0)<21600]
    recent=[shot for entry in entries[-20:] if entry.get('episode')!=str(ep.resolve()) for shot in entry.get('shots',[]) if not shot.get('exception')]
    for manifest in recent_checkpoints(ep):
        data=read(manifest)
        for old in data.get('shots',[])+data.get('clips',[]):
            others.add(old['key'])
            previous=Path(old.get('path',''))
            if previous.is_file():
                with previous.open('rb') as stream:oldsha=hashlib.file_digest(stream,'sha256').hexdigest()
                recent.append({'source':str(previous),'sha256':oldsha,'fingerprints':[old['dhash']] if old.get('dhash') else []})
    used_groups={source_group(r.get('source','')) for r in recent if source_group(r.get('source',''))}
    for key in others:
        if key in index and source_group(index[key]['path']):used_groups.add(source_group(index[key]['path']))
    assets=ep/'film/assets'
    media=ep/'素材断点.json'
    state=read(media)
    output=[]
    selection_data=read(selection)
    plan=read(ep/'plan.json') if (ep/'plan.json').is_file() else {}
    approved=None
    if plan.get('publicBrand'):
        from brand_editor import reviewed_keys
        approved=reviewed_keys(plan,read(scope/'素材选用.json').get('已看片',{}),'reviewedClips')
    viewport=selection_data.get('viewport',[88,550,WIDTH,HEIGHT])
    left_px,top_px,width,height=viewport
    if min(left_px,top_px)<0 or min(width,height)<=0 or left_px+width>1080 or top_px+height>1920:
        raise ValueError('实拍画幅超出竖屏画布')
    for spec in selection_data['scenes']:
        scene=timing['scenes'][spec['scene']]
        first=round(scene['start']*30)
        left=round(scene['duration']*30)
        for cut in spec['cuts']:
            requested=cut['key']
            if approved is not None and requested not in approved:
                raise ValueError('此实拍片段须核对当前原片里的品牌和包装：'+requested)
            original=index.get(requested,{}).get('path')
            if not original:raise FileNotFoundError('共享库里未找到已选实拍 '+requested)
            # Only editorially supplied alternatives have the same intended action.
            options=[requested]+[k for k in cut.get('alternatives',[]) if k!=requested and k in index and (approved is None or k in approved)]
            source=None; key=None
            for candidate in options:
                if candidate in others:continue
                f=(library/index[candidate]['path']).resolve()
                if not f.is_relative_to(library.resolve()) or not f.is_file():continue
                if source_group(f) and source_group(f) in used_groups:continue
                info=json.loads(subprocess.check_output([str(ff.with_name('ffprobe.exe')),'-v','error','-show_entries','format=duration','-of','json',str(f)]))
                if float(info['format']['duration'])+0.04 < float(cut.get('at',0))+min(left/30,float(cut['seconds'])):continue
                with f.open('rb') as stream:sha=hashlib.file_digest(stream,'sha256').hexdigest()
                if any(sha==r.get('sha256') for r in recent):continue
                try:fp=fingerprints(f,float(cut.get('at',0)))
                except (OSError,subprocess.SubprocessError):continue
                if fp and any(close(fp,r.get('fingerprints',[])) for r in recent):continue
                key=candidate;source=f;break
            if source is None:
                from material_audit import alternatives
                raise ValueError('实拍 '+requested+' 与近期素材重复或时长不足；请在分镜填写已审核的同动作 alternatives。'+alternatives((library/original).resolve(),recent))
            others.add(key)
            if source_group(source):used_groups.add(source_group(source))
            count=min(left,round(cut['seconds']*30))
            if count<=0:break
            crop_y=cut.get('cropY',.5)
            crop_x=cut.get('cropX',.5)
            begin=cut.get('at',0)
            if not source.is_file():raise FileNotFoundError(source)
            info=source.stat()
            color_info=json.loads(subprocess.check_output([str(ff.with_name('ffprobe.exe')),'-v','error','-select_streams','v:0',
                '-show_entries','stream=color_transfer','-of','json',str(source)]))
            transfer=color_info['streams'][0].get('color_transfer')
            hdr=transfer in ('arib-std-b67','smpte2084')
            signature_data=[key,info.st_size,info.st_mtime_ns,begin,count,crop_y,width,height]
            if crop_x!=.5:signature_data.append(['cropX',crop_x])
            if hdr:signature_data.append('bt709-hable-v1')
            signature=hashlib.sha256(json.dumps(signature_data).encode()).hexdigest()[:12]
            dest=assets/('field-'+key+'-'+signature+'.mp4')
            if not dest.is_file():
                pending=dest.with_suffix('.pending.mp4')
                color=('zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,'
                       'tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=limited,' if hdr else '')
                vf=(f'fps=30,scale={width}:{height}:force_original_aspect_ratio=increase,'
                    f'crop={width}:{height}:(iw-ow)*{crop_x}:(ih-oh)*{crop_y},setsar=1,'+color+'format=yuv420p')
                subprocess.run([str(ff),'-hide_banner','-loglevel','error','-y','-ss',str(begin),'-i',str(source),
                    '-an','-map_metadata','-1','-vf',vf,'-frames:v',str(count),'-c:v','libx264','-threads','2',
                    *(['-color_primaries','bt709','-color_trc','bt709','-colorspace','bt709'] if hdr else []),
                    '-crf','17','-preset','fast','-movflags','+faststart',str(pending)],check=True)
                pending.replace(dest)
            actual=int(subprocess.check_output([str(ff.with_name('ffprobe.exe')),'-v','error','-select_streams','v:0',
                '-show_entries','stream=nb_frames','-of','csv=p=0',str(dest)]).strip())
            if actual < count-1:
                raise ValueError('实拍选段超过源素材长度 '+source.name)
            count=min(count,actual)
            output.append(dict(scene=spec['scene'],key=key,path=str(source),asset=dest.name,
                               sourceStart=begin,startFrame=first,frames=count,cropY=crop_y,cropX=crop_x,
                               viewport=viewport,sampleRect=selection_data.get('sampleRect',[0,0,width,height])))
            output[-1].update(sourceSize=info.st_size,sourceMtime=info.st_mtime_ns)
            first+=count
            left-=count
    state['clips']=output
    tmp=media.with_suffix('.media.tmp')
    tmp.write_text(json.dumps(state,ensure_ascii=False,indent=2),'utf8')
    tmp.replace(media)
    return output


def video_tags(clips):
    tags=[]
    for i,c in enumerate(clips):
        x,y,w,h=c.get('viewport',[88,550,WIDTH,HEIGHT])
        fullscreen=(x,y,w,h)==(0,0,1080,1920)
        layer='story-footage' if fullscreen else 'factory-footage'
        style=f'position:absolute;left:{x}px;top:{y}px;width:{w}px;height:{h}px;'
        tags.append(f'<video id="fieldclip{i}" class="clip {layer}" style="{style}" data-start="{c["startFrame"]/30:.6f}" '
                    f'data-duration="{c["frames"]/30:.6f}" data-track-index="3" src="assets/{c["asset"]}" muted playsinline preload="auto"></video>')
    return ''.join(tags)


def verify_frames(ep, video, clips):
    import numpy as np

    def sample(path, frame, crop=''):
        data=subprocess.check_output([str(ff),'-v','error','-threads','1','-ss',f'{frame/30:.6f}',
            '-i',str(path),'-frames:v','1','-vf',crop+'scale=96:72,format=rgb24','-threads','1',
            '-f','rawvideo','-'])
        return np.frombuffer(data,np.uint8).reshape(72,96,3).astype(np.float32)

    result=[]
    for clip in clips:
        source=ep/'film/assets'/clip['asset']
        count=clip['frames']
        x,y,width,height=clip.get('viewport',[88,550,WIDTH,HEIGHT])
        sx,sy,sw,sh=clip.get('sampleRect',[0,0,width,height])
        if min(sx,sy)<0 or sw<90 or sh<70 or sx+sw>width or sy+sh>height:
            raise ValueError('实拍比对区域超出镜头范围')
        crop=f'crop={sw}:{sh}:{sx}:{sy},'
        errors=[]
        for frame in (round(count*.28),round(count*.74)):
            measured=sample(video,clip['startFrame']+frame,f'crop={sw}:{sh}:{x+sx}:{y+sy},')
            error=min(float(np.mean(np.abs(measured-sample(source,max(0,min(count-1,frame+delta)),crop))))
                      for delta in (0,-1,1))
            errors.append(round(error,2))
        if max(errors)>17:
            raise ValueError(f'成片未显示对应实拍选段 {clip["key"]}, 画面差值 {errors}')
        result.append(dict(asset=clip['asset'],key=clip['key'],sampleErrors=errors))
    return result
