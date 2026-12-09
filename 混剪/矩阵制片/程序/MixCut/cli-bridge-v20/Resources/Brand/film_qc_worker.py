"""Isolated NumPy/Pillow measurements for film_qc (Python 3.12 runtime)."""
from runtime_paths import path as runtime_path
import json,sys,wave
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont

def samples(path):
    with wave.open(str(path),'rb') as f:
        if f.getsampwidth()!=2 or f.getframerate()!=48000: raise ValueError('WAV 必须为 48k PCM16')
        channels=f.getnchannels();a=np.frombuffer(f.readframes(f.getnframes()),dtype='<i2').astype(np.float64)/32768
        return a.reshape(-1,channels).mean(axis=1)

def stereo_samples(path):
    with wave.open(str(path),'rb') as f:
        if f.getsampwidth()!=2 or f.getframerate()!=48000 or f.getnchannels() not in (1,2):
            raise ValueError('分轨必须为 48k PCM16 单声道或立体声')
        a=np.frombuffer(f.readframes(f.getnframes()),dtype='<i2').astype(np.float64).reshape(-1,f.getnchannels())/32768
        return np.repeat(a,2,axis=1) if a.shape[1]==1 else a

def logo(job):
    x0,y0,x1,y1=job['box'];original=Image.open(job['asset']).convert('RGBA');original_size=original.size
    src=np.asarray(original.resize((x1-x0,y1-y0),Image.Resampling.LANCZOS),dtype=np.float64)
    frame=np.asarray(Image.open(job['image']).convert('RGB').crop((x0,y0,x1,y1)),dtype=np.float64)
    mask=src[:,:,3]>240
    if int(mask.sum())<100: raise ValueError('商标透明模板有效像素不足')
    mae=float(np.abs(src[:,:,:3][mask]-frame[mask]).mean()); correlation=float(np.corrcoef(src[:,:,:3][mask].ravel(),frame[mask].ravel())[0,1])
    return {'logo_mae':mae,'logo_correlation':correlation,'logo_pixels':int(mask.sum()),'logo_asset_size':list(original_size)}

def voice_only(job):
    voice=samples(job['voice']); actual=samples(job['actual']);n=min(len(voice),len(actual))
    if n<4800: raise ValueError('音频太短')
    voice=voice[:n];actual=actual[:n]
    energy=float(np.dot(voice,voice))
    if energy<=1e-12: raise ValueError('人声母带为空')
    gain=float(np.dot(voice,actual)/energy); residual=actual-gain*voice
    residual_db=20*np.log10(max(float(np.sqrt(np.mean(residual**2))),1e-12)/max(float(np.sqrt(np.mean(actual**2))),1e-12))
    return {'voice_output_correlation':float(np.corrcoef(voice,actual)[0,1]),'voice_only_residual_db':float(residual_db)}

def voice_effects(job):
    v,e,mix,actual=map(stereo_samples,[job['voice'],job['effects'],job['mix'],job['actual']])
    n=min(map(len,(v,e,mix,actual)));v,e,mix,actual=(x[:n] for x in (v,e,mix,actual))
    rms=lambda x:float(np.sqrt(np.mean(x*x)))
    db=lambda x:float(20*np.log10(max(x,1e-12)))
    reference=samples(job['narration'])[:n];vm=v[:len(reference)].mean(axis=1)
    vg=float(np.dot(reference,vm)/max(np.dot(reference,reference),1e-12))
    voice_residual=db(rms(vm-vg*reference)/max(rms(vm),1e-12))
    if rms(e)>1e-7:
        X=np.column_stack((v.ravel(),e.ravel()));coefs,_,rank,_=np.linalg.lstsq(X,actual.ravel(),rcond=None)
        if rank<2:raise ValueError('人声与特效分轨无法独立验证')
    else:
        X=v.reshape(-1,1);coefs=np.array([float(np.dot(X[:,0],actual.ravel())/max(np.dot(X[:,0],X[:,0]),1e-12)),0.])
    residual=db(rms(actual-coefs[0]*v-coefs[1]*e)/max(rms(actual),1e-12))
    sum_residual=db(rms(mix-v-e)/max(rms(mix),1e-12)); mask=np.zeros(n,dtype=bool);checks=[];gaps=[]
    for event in job.get('events',[]):
        lo=int(event['frame'])*1920;hi=min(n,lo+round(float(event['duration_seconds'])*48000))
        if lo<0 or hi<=lo:raise ValueError('特效音位置无效')
        mask[lo:hi]=True;ev=e[lo:hi]; observed=actual[lo:hi]-v[lo:hi]*coefs[0]
        if rms(ev)<1e-7:raise ValueError('声明的特效音分轨为空')
        checks.append({'aac_correlation':float(np.corrcoef(ev.ravel(),observed.ravel())[0,1])})
    for i in range(0,n-4799,4800):
        er=rms(e[i:i+4800]);vr=rms(v[i:i+4800])
        if er>1e-5 and vr>.005:gaps.append(db(vr/er))
    return {'voice_only_residual_db':residual,'narration_voice_residual_db':voice_residual,'stem_sum_residual_db':sum_residual,'voice_component_gain':float(coefs[0]),'effect_component_gain':float(coefs[1]),'effect_rms':rms(e),'effect_outside_events_rms':rms(e[~mask]) if (~mask).any() else 0.,'effect_aac_events':checks,'effect_min_local_gap_db':min(gaps) if gaps else None}

def mix(job):
    v,m,mix,actual=map(stereo_samples,[job['voice'],job['music'],job['mix'],job['actual']]);e=stereo_samples(job['effects']) if job.get('effects') else np.zeros_like(m);lengths=[len(x) for x in (v,m,mix,actual,e)]
    if max(lengths)-min(lengths)>4800: raise ValueError('成片与最终分轨时长不一致')
    n=min(lengths);v,m,mix,actual,e=(x[:n] for x in (v,m,mix,actual,e))
    n=n//480*480
    if n<4800: raise ValueError('音频太短')
    v,m,mix,actual,e=(x[:n] for x in (v,m,mix,actual,e))
    narration=samples(job['narration'])
    if abs(len(narration)-n)>4800:raise ValueError('获批人声与成片时长不一致')
    narration=np.pad(narration[:n],(0,max(0,n-len(narration))))
    voice_mono=v.mean(axis=1);denom=float(np.dot(narration,narration))
    if denom<1e-10:raise ValueError('获批人声为空')
    voice_gain=float(np.dot(narration,voice_mono)/denom)
    voice_residual=20*np.log10(max(float(np.sqrt(np.mean((voice_mono-voice_gain*narration)**2))),1e-12)/max(float(np.sqrt(np.mean(voice_mono**2))),1e-12))
    sys.path.insert(0,str(runtime_path('workspace') / 'WHFactory/project/work/wanwuhui_1125'))
    from promo.foreground import foreground_curve
    speaking=foreground_curve(narration)>.65
    if not speaking.any():raise ValueError('没有可测量的人声段')
    vv=v[speaking]; mm=m[speaking]
    if np.sqrt(np.mean(mm**2))<1e-5:raise ValueError('说话区间配乐缺失或静音')
    stem_gap=20*np.log10(np.sqrt(np.mean(vv**2))/max(np.sqrt(np.mean(mm**2)),1e-12))
    rms=lambda x:float(np.sqrt(np.mean(x*x)))
    db=lambda x:float(20*np.log10(max(x,1e-12)))
    stem_residual=db(rms(mix-v-m-e)/max(rms(mix),1e-12))
    corr=float(np.corrcoef(mix.ravel(),actual.ravel())[0,1])
    gain=float(np.sum(actual*mix)/max(np.sum(mix*mix),1e-12))
    output_residual=db(rms(actual-gain*mix)/max(rms(actual),1e-12))
    # Fit the two components independently in the same speaking windows.
    av=actual.ravel();X=np.column_stack((v.ravel(),m.ravel(),e.ravel())) if rms(e)>1e-7 else np.column_stack((v.ravel(),m.ravel()))
    coefficients,_,rank,_=np.linalg.lstsq(X,av,rcond=None)
    if rank<2:raise ValueError('人声与配乐无法独立验证')
    gap=20*np.log10(max(rms(vv*coefficients[0]),1e-12)/max(rms(mm*coefficients[1]),1e-12))
    component_residual=db(rms(av-X@coefficients)/max(rms(av),1e-12))
    source=samples(job['music_reference']);music_mono=m.mean(axis=1);end=min(len(source),len(music_mono));correlations=[]
    for start in range(48000,end-24000,24000):
        aa=source[start:start+24000];bb=music_mono[start:start+24000]
        if rms(aa)>1e-4 and rms(bb)>1e-5:
            correlations.append(float(np.corrcoef(aa,bb)[0,1]))
    if len(correlations)<2:raise ValueError('所选配乐的可核验音频不足')
    effect_gain=float(coefficients[2]) if len(coefficients)>2 else 0.0
    event_checks=[]; mask=np.zeros(n,dtype=bool)
    for event in job.get('events',[]):
        lo=int(event['frame'])*1920;hi=min(n,lo+round(float(event['duration_seconds'])*48000))
        if lo<0 or hi<=lo or hi>n:raise ValueError('特效音位置超出成片')
        mask[lo:hi]=True;ev=e[lo:hi]; observed=actual[lo:hi]-v[lo:hi]*coefficients[0]-m[lo:hi]*coefficients[1]
        if rms(ev)<1e-7:raise ValueError('声明的特效音分轨为空')
        event_checks.append({'aac_correlation':float(np.corrcoef(ev.ravel(),observed.ravel())[0,1]),'effect_rms':rms(ev)})
    outside_effect_rms=rms(e[~mask]) if (~mask).any() else 0.
    local_gaps=[]
    for i in range(0,n-4799,4800):
        er=rms(e[i:i+4800]);vr=rms(v[i:i+4800])
        if er>1e-5 and vr>.005 and np.mean(speaking[i:i+4800])>.5:local_gaps.append(db(vr/er))
    return {'speaking_gap_db':float(gap),'stem_speaking_gap_db':float(stem_gap),'mix_output_correlation':corr,'mix_output_gain':gain,'mix_output_residual_db':output_residual,'stem_sum_residual_db':stem_residual,'voice_component_gain':float(coefficients[0]),'music_component_gain':float(coefficients[1]),'effect_component_gain':effect_gain,'effect_rms':rms(e),'effect_outside_events_rms':outside_effect_rms,'effect_aac_events':event_checks,'effect_min_local_gap_db':min(local_gaps) if local_gaps else None,'effect_speaking_gap_db':db(rms(v[speaking])/max(rms(e[speaking]),1e-12)),'component_residual_db':component_residual,'narration_voice_gain':voice_gain,'narration_voice_residual_db':float(voice_residual),'music_source_correlation_median':float(np.median(correlations)),'music_source_windows':len(correlations),'speaking_samples':int(speaking.sum()),'speaking_seconds':float(speaking.sum()/48000),'speaking_window_method':'promo.foreground.foreground_curve(narration)>0.65','measured_seconds':n/48000}

def effect_event(job):
    stem=stereo_samples(job['effects']); source=stereo_samples(job['source'])
    start=int(job['frame'])*1920; offset=round(float(job['source_onset_seconds'])*48000)
    count=round(float(job['duration_seconds'])*48000)
    a=stem[start:start+count];b=source[offset:offset+count]
    n=min(len(a),len(b));a=a[:n].ravel();b=b[:n].ravel()
    if n<480 or np.std(a)<1e-7 or np.std(b)<1e-7:raise ValueError('特效音事件为空')
    return {'correlation':float(np.corrcoef(a,b)[0,1]),'rms':float(np.sqrt(np.mean(a*a)))}

def visual_match(job):
    sys.path.insert(0,str(runtime_path('paddle_ocr') / 'packages'))
    import cv2
    def read(path,is_source=False):
        encoded=np.fromfile(path,dtype=np.uint8); image=cv2.imdecode(encoded,cv2.IMREAD_GRAYSCALE)
        if image is None:raise ValueError('不能读取镜头核对帧')
        shot=job.get('cutplan') or {}
        frame=shot.get('footageFrame')
        if frame:
            if is_source:
                x,y,w,h=map(int,shot['area']);image=image[y:y+h,x:x+w]
            else:
                x,y,w,h=map(int,frame['contentRect']);image=image[y:y+h,x:x+w]
            # Exclude the opening title wash at the top, and retain identical relative coordinates.
            return image[int(image.shape[0]*.45):int(image.shape[0]*.9),:]
        if is_source and shot.get('mode')=='fill':
            try:
                left,top,w,h=map(int,shot['area']);fx=float(shot['fx']);fy=float(shot['fy']);zoom=float(shot['zoom'])
                if left>=0 and top>=0 and w>0 and h>0 and left+w<=image.shape[1] and top+h<=image.shape[0] and zoom>0:
                    even=lambda n:2*int(n//2)
                    cw=max(4,even(min(w,h*9/16)/zoom));ch=max(4,even(cw/(9/16)));ch=min(ch,h);cw=min(cw,w)
                    x=even(max(0,min(w-cw,fx*w-cw/2)));y=even(max(0,min(h-ch,fy*h-ch/2)))
                    image=image[top+y:top+y+ch,left+x:left+x+cw]
            except (KeyError,ValueError,TypeError,OverflowError):pass
        return image[int(image.shape[0]*.28):int(image.shape[0]*.70),:]
    source=read(job['source'],True);film=read(job['film']);detector=cv2.SIFT_create(nfeatures=1800)
    scaled=cv2.resize(source,(film.shape[1],film.shape[0]),interpolation=cv2.INTER_AREA).astype(np.float64); observed=film.astype(np.float64)
    pixel_mae=float(np.mean(np.abs(scaled-observed))); source_std=float(scaled.std()); output_std=float(observed.std())
    pixel_corr=float(np.corrcoef(scaled.ravel(),observed.ravel())[0,1]) if source_std>1 and output_std>1 else 0.0
    result={'pixel_mae':pixel_mae,'pixel_correlation':pixel_corr,'source_std':source_std,'output_std':output_std}
    kp1,desc1=detector.detectAndCompute(source,None);kp2,desc2=detector.detectAndCompute(film,None)
    if desc1 is None or desc2 is None:return {**result,'matches':0,'inliers':0}
    pairs=cv2.BFMatcher().knnMatch(desc1,desc2,k=2);matches=[a for pair in pairs if len(pair)==2 for a,b in [pair] if a.distance<.72*b.distance]
    if len(matches)<6:return {**result,'matches':len(matches),'inliers':0}
    src=np.float32([kp1[m.queryIdx].pt for m in matches]);dst=np.float32([kp2[m.trainIdx].pt for m in matches])
    _,mask=cv2.findHomography(src,dst,cv2.RANSAC,4.0)
    return {**result,'matches':len(matches),'inliers':int(mask.sum()) if mask is not None else 0}

def caption_match(job):
    image=Image.open(job['image']).convert('RGB'); width,height=image.size
    font_path=Path(str(runtime_path('fonts') / 'msyhbd.ttc'))
    px=job['size'];face=ImageFont.truetype(str(font_path),px)
    while face.getlength(job['text'])>width*.875:
        px-=1;face=ImageFont.truetype(str(font_path),px)
    mask=Image.new('L',image.size);draw=ImageDraw.Draw(mask)
    anchor=(width//2,job['baseline']);draw.text(anchor,job['text'],font=face,anchor='ms',fill=255,stroke_width=0)
    box=draw.textbbox(anchor,job['text'],font=face,anchor='ms',stroke_width=2)
    x0,y0,x1,y1=box;x0=max(0,x0-3);y0=max(0,y0-3);x1=min(width,x1+3);y1=min(height,y1+3)
    expected=np.asarray(mask)[y0:y1,x0:x1]>180
    rgb=np.asarray(image)[y0:y1,x0:x1];observed=(rgb[:,:,0]>205)&(rgb[:,:,1]>205)&(rgb[:,:,2]>205)
    overlap=int((expected&observed).sum()); ep=int(expected.sum()); op=int(observed.sum())
    if min(ep,op)==0: raise ValueError('字幕像素不足')
    glyphs=[];left=width/2-face.getlength(job['text'])/2
    for i,char in enumerate(job['text']):
        if char.isspace():continue
        a=max(x0,round(left+face.getlength(job['text'][:i])))-x0
        b=min(x1,round(left+face.getlength(job['text'][:i+1])))-x0
        if b<=a:continue
        e=expected[:,a:b];o=observed[:,a:b];n=int(e.sum());m=int(o.sum());both=int((e&o).sum())
        if n>=3 and m>=3:glyphs.append({'char':char,'precision':both/m,'recall':both/n})
        elif n>=3:raise ValueError('字幕单字像素缺失')
    return {'f1':float(2*overlap/(ep+op)),'precision':float(overlap/op),'recall':float(overlap/ep),'box':[x0,y0,x1,y1],'font_px':px,'glyphs':glyphs}

def subtitle_image(job):
    image=Image.open(job['image']).convert('L')
    image=image.crop((0,round(image.height*.65),image.width,round(image.height*.94))).point(lambda n:0 if n>180 else 255)
    image.resize((image.width*2,image.height*2),Image.Resampling.LANCZOS).save(job['output'])
    return {'output':job['output']}

def caption_card(job):
    """Compare rendered caption ink with the clean expected glyph mask."""
    card=Image.open(job['card']).convert('RGBA');width,height=card.size
    text=job['text'];px=int(job['size']);baseline=int(job['baseline'])
    font_path=Path(str(runtime_path('fonts') / 'msyhbd.ttc'))
    face=ImageFont.truetype(str(font_path),px)
    while face.getlength(text)>width*.875:
        px-=1;face=ImageFont.truetype(str(font_path),px)
    expected=Image.new('RGBA',card.size);draw=ImageDraw.Draw(expected)
    draw.text((width//2,baseline),text,font=face,anchor='ms',fill='#FFFEF8',stroke_width=1,stroke_fill=(37,45,39,220))
    y0=max(0,1100-px*2);y1=min(height,1600+max(30,px//2))
    a=np.asarray(card)[y0:y1,:,:];b=np.asarray(expected)[y0:y1,:,:]
    actual=(a[:,:,:3].min(axis=2)>=240)&(a[:,:,3]>=240)
    wanted=(b[:,:,:3].min(axis=2)>=240)&(b[:,:,3]>=240)
    n=int(wanted.sum());m=int(actual.sum());effective=baseline
    if n and m:
        delta=int(np.where(actual)[0].min()-np.where(wanted)[0].min())
        effective=baseline+delta
        shifted=np.zeros_like(wanted)
        if delta>=0 and delta<len(wanted):shifted[delta:]=wanted[:len(wanted)-delta]
        elif delta<0 and -delta<len(wanted):shifted[:delta]=wanted[-delta:]
        wanted=shifted
    overlap=int((actual&wanted).sum())
    if not n:return {'passed':m==0,'expected_pixels':0,'actual_pixels':m,'precision':1. if not m else 0.,'recall':1.,'box':[0,y0,width,y1],'font_px':px}
    if not m:return {'passed':False,'expected_pixels':n,'actual_pixels':0,'precision':0.,'recall':0.,'box':[0,y0,width,y1],'font_px':px}
    precision=overlap/m;recall=overlap/n
    return {'passed':1100<=effective<=1600 and precision>=.995 and recall>=.995,'expected_pixels':n,'actual_pixels':m,'precision':float(precision),'recall':float(recall),'box':[0,max(0,effective-px*2),width,min(height,effective+max(30,px//2))],'font_px':px,'baseline':effective}

def subtitle_frame_diff(job):
    """Find added light ink in the caption band against the actual graph reconstruction."""
    sys.path.insert(0,str(runtime_path('paddle_ocr') / 'packages'))
    import cv2
    source=np.asarray(Image.open(job['source']).convert('RGB'),dtype=np.int16)
    actual=np.asarray(Image.open(job['film']).convert('RGB'),dtype=np.int16)
    if source.shape!=actual.shape:raise ValueError('字幕帧尺寸不一致')
    x,y,w,h=map(int,job['box']);a=source[y:y+h,x:x+w];b=actual[y:y+h,x:x+w]
    if not a.size or a.shape!=b.shape:raise ValueError('字幕帧区域无效')
    mask=((b.min(axis=2)>205)&(a.min(axis=2)<160)&((b-a).mean(axis=2)>45)).astype('uint8')
    n,_,stats,_=cv2.connectedComponentsWithStats(mask,8)
    components=[{'box':[int(x+sx),int(y+sy),int(sw),int(sh)],'pixels':int(area)} for sx,sy,sw,sh,area in stats[1:n] if area>=6 and sw>=2 and sh>=2]
    return {'extra_components':components,'extra_pixels':int(mask.sum()),'mae':float(np.abs(a-b).mean()),'passed':not components}

def title_image(job):
    image=Image.open(job['image']).convert('RGB'); x0,y0,x1,y1=job['box']
    bounds=(max(0,x0-21),max(0,y0-26),min(image.width,x1+18),min(image.height,y1+21))
    image=image.crop(bounds).convert('L').point(lambda n:0 if n<205 else 255)
    image.resize((image.width*2,image.height*2),Image.Resampling.LANCZOS).save(job['output'])
    return {'title_crop':list(bounds)}

def title_match(job):
    image=np.asarray(Image.open(job['image']).convert('RGB'))
    width=image.shape[1]; lines=job['lines'];left=job['left'];px=job['size']
    face=ImageFont.truetype(job['font'],px)
    while px>48 and max(face.getlength(line) for line in lines)>width-2*left:
        px-=1;face=ImageFont.truetype(job['font'],px)
    mask=Image.new('L',(width,image.shape[0]));draw=ImageDraw.Draw(mask); boxes=[]; glyph_boxes=[]
    for i,line in enumerate(lines):
        y=206+i*154
        # Each colored run is top-anchored by the factory title compositor.
        # A one-stroke character starts at a different height in a separate run.
        accent=job.get('accent_word')
        parts=line.partition(accent) if accent else (line,)
        pen=left
        for part in parts:
            if part:
                draw.text((pen,y),part,font=face,anchor='lt',fill=255)
                pen+=face.getlength(part)
        boxes.append(draw.textbbox((left,y),line,font=face,anchor='lt'))
        for j,char in enumerate(line):
            if char.isspace():continue
            x0=round(left+face.getlength(line[:j]));x1=round(left+face.getlength(line[:j+1]))
            glyph_boxes.append((char,x0,max(0,boxes[-1][1]-2),x1,min(image.shape[0],boxes[-1][3]+2)))
    expected=np.asarray(mask)>180
    observed=(image[:,:,0]<125)&(image[:,:,1]<145)&(image[:,:,2]<125)
    # Restrict the comparison to the actual independently regenerated title
    # line rectangles; no logo, caption, or later image content is exempted.
    roi=np.zeros(expected.shape,dtype=bool)
    for x0,y0,x1,y1 in boxes:roi[max(0,y0-2):min(image.shape[0],y1+2),max(0,x0-2):min(width,x1+2)]=True
    observed &= roi; expected &= roi
    overlap=int((expected&observed).sum());ep=int(expected.sum());op=int(observed.sum())
    if not ep or not op:raise ValueError('标题字形像素不足')
    glyphs=[]
    for char,x0,y0,x1,y1 in glyph_boxes:
        e=expected[y0:y1,max(0,x0):min(width,x1)];o=observed[y0:y1,max(0,x0):min(width,x1)]
        epix=int(e.sum());opix=int(o.sum());inter=int((e&o).sum())
        if epix<3 or opix<3:raise ValueError('标题单字像素不足')
        glyphs.append({'char':char,'precision':inter/opix,'recall':inter/epix,'box':[x0,y0,x1-x0,y1-y0]})
    return {'precision':overlap/op,'recall':overlap/ep,'font_px':px,'boxes':[list(x) for x in boxes],'glyphs':glyphs}

def label_match(job):
    image=Image.open(job['image']).convert('RGB');face=ImageFont.truetype(job['font'],36)
    layer=Image.new('L',image.size);draw=ImageDraw.Draw(layer)
    draw.text((1030,89),job['text'],font=face,anchor='rm',fill=255)
    box=draw.textbbox((1030,89),job['text'],font=face,anchor='rm')
    x0,y0,x1,y1=box;x0=max(0,x0-4);y0=max(0,y0-4);x1=min(image.width,x1+4);y1=min(image.height,y1+4)
    expected=np.asarray(layer)[y0:y1,x0:x1]>180;rgb=np.asarray(image)[y0:y1,x0:x1]
    observed=(rgb[:,:,0]>205)&(rgb[:,:,1]>205)&(rgb[:,:,2]>205)
    ep=int(expected.sum());op=int(observed.sum());overlap=int((expected&observed).sum())
    if not ep or not op:raise ValueError('标注像素不足')
    return {'precision':overlap/op,'recall':overlap/ep,'box':[x0,y0,x1,y1]}

def region_match(job):
    source=Image.open(job['source']).convert('RGB');film=Image.open(job['film']).convert('RGB')
    if abs(source.width/source.height-film.width/film.height)>.003:raise ValueError('源与成片画幅不匹配')
    source=source.resize(film.size,Image.Resampling.LANCZOS)
    x,y,w,h=job['box'];pad=4
    rect=(max(0,x-pad),max(0,y-pad),min(film.width,x+w+pad),min(film.height,y+h+pad))
    a=np.asarray(source.crop(rect),dtype=np.float64);b=np.asarray(film.crop(rect),dtype=np.float64)
    if not a.size or a.shape!=b.shape:raise ValueError('局部对照区域无效')
    return {'mae':float(np.abs(a-b).mean()),'box':list(rect),'source_size':[source.width,source.height]}

def factory_graph(job):
    import ast,types
    path=Path(job['cut']);tree=ast.parse(path.read_text(encoding='utf-8-sig'))
    nodes=[o for o in tree.body if (isinstance(o,ast.FunctionDef) and o.name in ('even','rect','graph')) or
           (isinstance(o,ast.Assign) and any(isinstance(n,ast.Name) and n.id=='FPS' for n in o.targets))]
    module=types.ModuleType('factory_graph');module.np=np;exec(compile(ast.Module(nodes,type_ignores=[]),str(path),'exec'),module.__dict__)
    return {'graph':module.graph(job['shot'])}

def card_uniform(job):
    image=Image.open(job['card']).convert('RGBA');x,y,w,h=map(int,job['box'])
    a=np.asarray(image.crop((x,y,x+w,y+h)),dtype=np.int16)
    if not a.size:return {'uniform':False}
    spread=a.max(axis=(0,1))-a.min(axis=(0,1))
    row_spread=a.max(axis=1)-a.min(axis=1)
    row_mean=a.mean(axis=1)
    changes=np.abs(np.diff(row_mean,axis=0))
    premultiplied=row_mean[:,:3]*row_mean[:,3:4]/255
    alpha_delta=np.diff(row_mean[:,3])
    smooth=bool(np.all(row_spread<=2) and (not changes.size or (np.all(np.abs(np.diff(premultiplied,axis=0))<=3) and np.all(changes[:,3]<=3)))
                and (np.all(alpha_delta>=-1) or np.all(alpha_delta<=1))
                and a[:,:,3].max()<215)
    uniform=bool(np.all(spread<=25))
    return {'uniform':uniform or smooth,'channel_spread':spread.tolist(),'smooth_vertical_gradient':smooth}

def still_source(job):
    a=np.asarray(Image.open(job['first']).convert('RGB'),dtype=np.int16)
    b=np.asarray(Image.open(job['second']).convert('RGB'),dtype=np.int16)
    if a.shape!=b.shape:raise ValueError('源帧画幅不一致')
    delta=np.abs(a-b)
    return {'mae':float(delta.mean()),'changed_fraction':float(np.any(delta>6,axis=2).mean())}

if __name__=='__main__':
    job=json.load(sys.stdin);fn={'logo':logo,'mix':mix,'effect_event':effect_event,'voice_effects':voice_effects,'title':title_image,'title_match':title_match,'label_match':label_match,'region_match':region_match,'factory_graph':factory_graph,'card_uniform':card_uniform,'still_source':still_source,'subtitle':subtitle_image,'caption_match':caption_match,'caption_card':caption_card,'subtitle_frame_diff':subtitle_frame_diff,'voice_only':voice_only,'visual_match':visual_match}[job['kind']]
    print(json.dumps(fn(job),ensure_ascii=False,allow_nan=False))
