"""Decoded-frame quality checks for authored science videos."""
from pathlib import Path
import json
import subprocess
import numpy as np
from PIL import Image, ImageDraw
from science_history import FF, PROBE, digest, read, save

W,H=180,320

def frames(path):
    proc=subprocess.Popen([str(FF),'-v','error','-i',str(path),'-an','-vf',f'scale={W}:{H}:flags=area,format=rgb24','-f','rawvideo','-'],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    size=W*H*3
    while True:
        data=proc.stdout.read(size)
        if not data: break
        if len(data)!=size: raise ValueError('视频帧解码不完整')
        yield np.frombuffer(data,dtype=np.uint8).reshape(H,W,3).copy()
    err=proc.stderr.read(); code=proc.wait()
    if code: raise ValueError('视频解码失败: '+err.decode(errors='replace')[-500:])

def content(frame):
    # Exclude corner trademark and bottom caption area in both source and export.
    return frame[48:235, 15:165]


def features(frame):
    crop=content(frame)
    im=Image.fromarray(crop)
    gray=np.asarray(im.convert('L').resize((12,16),Image.Resampling.BILINEAR),dtype=np.float32)
    gray=(gray-gray.mean())/max(float(gray.std()),12.)
    gy,gx=np.gradient(gray)
    gradient=np.hypot(gx,gy)
    gradient=gradient/max(float(gradient.mean()),.12)
    color=np.asarray(im.resize((6,8),Image.Resampling.BILINEAR),dtype=np.float32).mean((0,1)).tolist()
    return gray,gradient,color


def structure_distance(a,b):
    # Trim the most changed cells so a moving small object or a text change
    # cannot by itself manufacture a new shot.
    values=np.abs(a[0]-b[0])*.65+np.abs(a[1]-b[1])*.35
    return float(np.mean(np.sort(values.ravel())[:int(values.size*.8)]))


def pixel_error(a,b):
    return float(np.mean(np.abs(content(a).astype(np.float32)-content(b).astype(np.float32))))


def validate_genre(project,plan,ep=None):
    script=''.join(line for scene in plan.get('scenes',[]) for line in scene.get('lines',[]))
    shots=project['shots']; live=0
    for shot in shots:
        kind=shot.get('kind'); spoken=shot.get('narration'); action=shot.get('action')
        if kind not in ('图解动画','实拍') or not isinstance(spoken,str) or not spoken.strip() or spoken not in script or not isinstance(action,str) or not action.strip():
            raise ValueError('每镜须标注图解动画/实拍、原稿逐字口播和对应动作：'+str(shot.get('id')))
        if kind=='实拍':
            live+=1
            if ep is not None:
                from science_framing_qc import validate_frame
                validate_frame(ep,shot)
            continue
        if ep is not None:
            source=Path(ep)/shot['source']
            files=[source] if source.is_file() else list(source.rglob('*'))
            texts=[p.read_text('utf8',errors='ignore') for p in files if p.is_file() and p.suffix.lower() in ('.html','.jsx','.tsx','.js','.ts','.css') and p.name!='gsap.min.js']
            code='\n'.join(texts)
            import re
            if not code or re.search(r'(?i)<\s*(?:Art|Live|video|Img)\b|\.(?:jpe?g|webp|gif|mp4|webm|mov)\b',code):
                raise ValueError('图解动画镜不能使用整景底图或视频：'+shot['id'])
            pngs=set(re.findall(r"[A-Za-z0-9_.-]+\.png",code,re.I))
            has_image=bool(re.search(r'(?i)<\s*(?:img|image)\b|staticFile\s*\(',code))
            assets=shot.get('visualAssets',[])
            if has_image or pngs:
                if not isinstance(assets,list) or not assets or not pngs:
                    raise ValueError('图解中的单物件须显式声明透明 PNG 素材：'+shot['id'])
                declared={}
                for asset in assets:
                    path=Path(ep)/str(asset.get('path',''))
                    bbox=asset.get('placement')
                    if asset.get('role')!='单物件' or not path.is_file() or path.suffix.lower()!='.png' or digest(path)!=asset.get('sha256'):
                        raise ValueError('单物件素材路径、角色或哈希不符：'+shot['id'])
                    if not isinstance(bbox,list) or len(bbox)!=4 or any(not isinstance(x,(int,float)) for x in bbox) or not (0<=bbox[0]<=1 and 0<=bbox[1]<=1 and 0<bbox[2]<=1 and 0<bbox[3]<=1 and bbox[0]+bbox[2]<=1 and bbox[1]+bbox[3]<=1 and bbox[2]*bbox[3]<=.25):
                        raise ValueError('单物件需声明不超过画面四分之一的归一化位置：'+shot['id'])
                    with Image.open(path) as im:
                        if 'A' not in im.getbands() or im.getchannel('A').getextrema()[0]>=255:
                            raise ValueError('图解素材须是有透明背景的单物件 PNG：'+shot['id'])
                    declared[path.name]=asset
                if pngs!=set(declared):raise ValueError('图解素材与源码中的 PNG 引用不一致：'+shot['id'])
            elif assets:raise ValueError('图解素材声明未在源码中使用：'+shot['id'])
        e=shot.get('evidence')
        if not isinstance(e,dict) or not isinstance(e.get('subject'),str) or not e['subject'].strip() or not isinstance(e.get('changes'),list) or len(e['changes'])<2 or any(not isinstance(x,str) or not x.strip() for x in e['changes']) or len({x.strip() for x in e['changes']})<2:
            raise ValueError('图解动画须记录主体及至少两项可见状态变化：'+str(shot.get('id')))
    if not 1<=live<=3:raise ValueError('整片实拍镜数须为 1 至 3 镜')
    return True


def local_animation(samples):
    """Measure residual change after searching for global integer translation.

    This rejects static imagery and simple pans; it is not a semantic classifier.
    The director must review evidence against the spoken subject.
    """
    comparisons=[]
    for a,b in zip(samples,samples[1:]):
        a=a.astype(np.float32);b=b.astype(np.float32);best=None
        for dy in range(-4,5):
            for dx in range(-4,5):
                aa=a[4+max(0,dy):a.shape[0]-4+min(0,dy),4+max(0,dx):a.shape[1]-4+min(0,dx)]
                bb=b[4+max(0,-dy):b.shape[0]-4+min(0,-dy),4+max(0,-dx):b.shape[1]-4+min(0,-dx)]
                diff=np.mean(np.abs(aa-bb),axis=2)
                score=float(np.mean(diff));item=(score,float(np.mean(diff>18)),dx,dy)
                if best is None or item[0]<best[0]:best=item
        comparisons.append(dict(residual=round(best[0],3),changedFraction=round(best[1],4),translation=[best[2],best[3]]))
    meaningful=sum(x['residual']>=6.0 and x['changedFraction']>=.08 for x in comparisons)
    return dict(comparisons=comparisons,meaningfulIntervals=meaningful,passed=meaningful>=2)


def check(ep, video):
    ep=Path(ep); project=read(ep/'visual-project.json'); shots=project['shots']
    metadata=json.loads(subprocess.check_output([str(PROBE),'-v','error','-select_streams','v:0','-show_entries','stream=color_range,color_space,color_transfer,color_primaries','-of','json',str(video)]))['streams'][0]
    edges=[]; n=0
    for shot in shots[:-1]:
        n+=shot['frames']; edges.append(n)
    expected=sum(s['frames'] for s in shots)
    selected={0,expected-1,*[i for e in edges for i in range(e-3,e+3)]}
    selected.update(range(0,expected,15))
    offset=0
    for shot in shots:
        if shot.get('kind')=='实拍':
            selected.update(offset+round((shot['frames']-1)*t) for t in (.2,.5,.8))
        offset+=shot['frames']
    samples={}; black=[]; last=None; frozen=0; max_frozen=0
    decoded_features=[]; decoded_colors=[]; decoded_small=[]
    for i,frame in enumerate(frames(video)):
        if i in selected: samples[i]=frame
        decoded_features.append(features(frame))
        decoded_small.append(np.asarray(Image.fromarray(content(frame)).resize((24,30),Image.Resampling.BILINEAR),dtype=np.int16))
        area=frame[25:245,10:170].astype(np.int16)
        if float(frame.mean())<3: black.append(i)
        if last is not None and np.mean(np.abs(area-last))<0.35: frozen+=1
        else: frozen=0
        max_frozen=max(max_frozen,frozen); last=area
    count=i+1 if 'i' in locals() else 0
    errors=[]
    try: validate_genre(project,read(ep/'plan.json'),ep)
    except (ValueError,KeyError,TypeError) as err: errors.append('动画讲解方案不合格：'+str(err))
    if any(metadata.get(k)!=v for k,v in (('color_space','bt709'),('color_transfer','bt709'),('color_primaries','bt709'),('color_range','tv'))):
        errors.append('成片色彩标记不是统一的 Rec.709 限幅')
    if count!=expected: errors.append(f'实际帧数 {count} 与作者工程 {expected} 不一致')
    if black: errors.append(f'发现黑帧 {len(black)} 帧')
    if max_frozen>=150: errors.append('发现连续五秒冻结画面')
    seconds=list(range(0,min(count,expected),30))
    if count and count-1 not in seconds: seconds.append(count-1)
    # Detect a sustained hard cut in decoded consecutive frames. A gradual camera
    # move cannot accumulate into a cut: the jump must exceed the local motion
    # baseline at one frame and persist across three frames on either side.
    jumps=np.array([structure_distance(a,b) for a,b in zip(decoded_features,decoded_features[1:])],dtype=float)
    pixels=np.array([np.mean(np.abs(a-b)) for a,b in zip(decoded_small,decoded_small[1:])],dtype=float)
    candidates=[]
    for boundary in range(3,max(3,count-3)):
        index=boundary-1
        context=np.r_[jumps[max(0,index-30):max(0,index-3)],jumps[index+4:min(len(jumps),index+31)]]
        baseline=float(np.percentile(context,95)) if len(context) else 0.
        delta=float(jumps[index]);pixel=float(pixels[index])
        if delta<max(.32,baseline*3.) or pixel<12: continue
        previous=decoded_features[boundary-3];following=decoded_features[boundary+2]
        persistence=structure_distance(previous,following)
        gray_change=np.abs(decoded_features[index][0]-decoded_features[boundary][0])
        coverage=float(np.mean(gray_change>.35))
        if persistence<.30 or coverage<.30: continue
        candidates.append(dict(frame=boundary,structureJump=round(delta,4),pixelJump=round(pixel,3),
                               localMotion95=round(baseline,4),persistence=round(persistence,4),coverage=round(coverage,3)))
    # Deduplicate a multi-frame transition, retaining its strongest actual jump.
    cuts=[]
    for candidate in candidates:
        if cuts and candidate['frame']-cuts[-1]['frame']<=6:
            if candidate['structureJump']>cuts[-1]['structureJump']: cuts[-1]=candidate
        else: cuts.append(candidate)
    cut_frames=[0]+[cut['frame'] for cut in cuts]+[count]
    segments=[dict(startFrame=a,endFrame=b,seconds=round((b-a)/30,3)) for a,b in zip(cut_frames,cut_frames[1:])]
    longest=max((segment['seconds'] for segment in segments),default=0)
    if len(segments)<8: errors.append(f'实际识别构图仅 {len(segments)} 段，少于 8 段')
    if longest>5: errors.append(f'连续同构图 {longest:.2f} 秒，超过 5 秒')
    thumbs=[]
    for j in seconds:
        if j not in samples: continue
        im=Image.fromarray(samples[j]).resize((180,320)); draw=ImageDraw.Draw(im)
        draw.rectangle((124,300,179,319),fill='black');draw.text((130,303),f'{j/30:.2f}s',fill='white')
        thumbs.append(im)
    if thumbs:
        cols=8; rows=(len(thumbs)+cols-1)//cols
        sheet=Image.new('RGB',(cols*180,rows*320),'#222')
        for k,im in enumerate(thumbs): sheet.paste(im,((k%cols)*180,(k//cols)*320))
        sheet.save(ep/'每秒帧总览.jpg',quality=88)
    boundaries=[]
    for idx,e in enumerate(edges):
        detected=next((cut for cut in cuts if abs(cut["frame"]-e)<=2),None)
        if detected is None: errors.append(f"第 {idx+1} 个声明接缝未识别出持续换场")
        source_frames=[]; evidence=[]
        for shot,which in ((shots[idx],'tail'),(shots[idx+1],'head')):
            path=ep/'directed'/'shots'/(shot['id']+'.mp4')
            if not path.is_file(): errors.append('缺少镜头文件 '+shot['id']);source_frames.append([]);continue
            decoded=[]
            for k,f in enumerate(frames(path)):
                if (which=='tail' and k>=shot['frames']-3) or (which=='head' and k<3): decoded.append(f)
            source_frames.append(decoded)
        left,right=source_frames
        pairs=list(zip([samples.get(i) for i in range(e-3,e+3)],left+right)) if len(left)==3 and len(right)==3 else []
        errors6=[round(pixel_error(actual,source),3) if actual is not None else None for actual,source in pairs]
        if len(errors6)!=6 or any(v is None or v>12 for v in errors6): errors.append(f'第 {idx+1} 个接缝多帧与源镜头不匹配')
        duplicated=0; source_difference=None; structure=None; color_delta=None
        if len(left)==3 and len(right)==3 and all(j in samples for j in range(e-3,e+3)):
            source_difference=pixel_error(left[-1],right[0])
            export_difference=pixel_error(samples[e-1],samples[e])
            duplicated=int(export_difference<.35 and source_difference>=1.)
            if duplicated: errors.append(f'第 {idx+1} 个接缝混入重复帧')
            af,bf=features(samples[e-1]),features(samples[e]);structure=round(structure_distance(af,bf),4)
            color_delta=round(float(np.mean(np.abs(np.asarray(af[2])-np.asarray(bf[2])))),3)
            # A deliberate cut may change colour; only mismatches against each source count.
        boundaries.append(dict(frame=e,seconds=round(e/30,3),left=shots[idx]['id'],right=shots[idx+1]['id'],
            sourceMeanError=errors6,sourceCutDifference=source_difference,structureDifference=structure,
            colorBlockDifference=color_delta,duplicateFrames=duplicated,detectedCut=detected))
    from science_framing_qc import validate_frame,audit_pixels
    framing=[];position=0
    animation=[]
    for shot in shots:
        length=shot['frames']; indices=[min(count-1,position+int((length-1)*p)) for p in (.1,.35,.6,.85)]
        # Use the continuously decoded low-resolution content rather than stated movement.
        observed=local_animation([decoded_small[i] for i in indices]) if indices and min(indices)>=0 and max(indices)<count else dict(passed=False,comparisons=[],meaningfulIntervals=0)
        item=dict(id=shot['id'],kind=shot.get('kind'),narration=shot.get('narration'),action=shot.get('action'),declaredEvidence=shot.get('evidence'),**observed)
        animation.append(item)
        if shot.get('kind')=='实拍':
            try:
                spec=validate_frame(ep,shot)
                points=[position+round((length-1)*t) for t in (.2,.5,.8)]
                observed_frame=audit_pixels([samples[k] for k in points if k in samples],spec['rect'],spec['titleRect'])
                if len([k for k in points if k in samples])!=3 or not observed_frame['passed']:
                    errors.append('实拍画框未通过实际画面检查：'+shot['id'])
                framing.append(dict(id=shot['id'],spec=spec,sampleFrames=points,**observed_frame))
            except (ValueError,KeyError,OSError,subprocess.SubprocessError) as err:
                errors.append('实拍画框不合格：'+str(err));framing.append(dict(id=shot['id'],passed=False,reason=str(err)))
        if shot.get('kind')=='图解动画' and not observed['passed']:errors.append('动画镜缺少可见局部状态变化或仅整体平移：'+shot['id'])
        position+=length
    signatures=[]
    for shot in shots:
        path=ep/'directed'/'shots'/(shot['id']+'.engine.json')
        if not path.is_file(): errors.append('缺少引擎证据 '+shot['id']);continue
        evidence=read(path)
        shot_path=ep/'directed'/'shots'/(shot['id']+'.mp4')
        if evidence.get('engine')!=shot['engine'] or not shot_path.is_file() or evidence.get('sha256')!=digest(shot_path):
            errors.append('镜头引擎证据或文件哈希不一致 '+shot['id'])
        video_info=evidence.get('video',{})
        if any(video_info.get(k)!=v for k,v in (('color_space','bt709'),('color_transfer','bt709'),('color_primaries','bt709'),('color_range','tv'))):
            errors.append('镜头色彩管线不一致 '+shot['id'])
        signatures.append(dict(id=shot['id'],engine=shot['engine'],evidence=evidence,sha256=digest(path)))
    report=dict(videoSHA256=digest(video),colorMetadata=metadata,frameCount=count,expectedFrames=expected,blackFrames=black,maxFrozenFrames=max_frozen,maxSimilarStructureSeconds=longest,longestCompositionSeconds=longest,actualShotCount=len(segments),actualSegments=segments,detectedCuts=cuts,undeclaredCuts=[c for c in cuts if all(abs(c["frame"]-e)>2 for e in edges)],qcVersion=5,animationEvidence=animation,footageFraming=framing,boundaries=boundaries,shots=signatures,errors=errors,passed=not errors)
    save(ep/'画面质检.json',report)
    if errors: raise ValueError('画面质检未通过：'+'；'.join(errors))
    return report

