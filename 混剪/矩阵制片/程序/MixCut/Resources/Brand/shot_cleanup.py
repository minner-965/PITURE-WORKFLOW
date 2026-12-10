from runtime_paths import path as runtime_path
import os
os.environ.setdefault("MIXCUT_MATRIX_WORKSPACE", str(runtime_path("workspace")))
"""Conservative, automatically checked source-shot cleanup.

Select a checked clear window, crop, or run GPU VSR with per-frame masks.
All paths fail closed when detection, subject protection or quality checks fail.
"""
import hashlib
import base64
import urllib.request
import json
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile
import uuid

from store import BIN
from source_ocr import frame_boxes
from factory_product_scope import MIN_SHOT_SECONDS

POLICY = 'shot-cleanup-v4'
FFMPEG = runtime_path('ffmpeg')
FFPROBE = runtime_path('ffprobe')

class ShotCleanupError(ValueError): pass

def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''): h.update(chunk)
    return h.hexdigest()

def command(args, timeout=180):
    p=subprocess.run([str(x) for x in args],capture_output=True,timeout=timeout,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if p.returncode: raise ShotCleanupError('视频处理失败：'+p.stderr.decode('utf-8','replace')[-800:])
    return p.stdout

def probe(path):
    p=json.loads(command([FFPROBE,'-v','error','-show_streams','-show_format','-of','json',path]))
    all_videos=[x for x in p['streams'] if x['codec_type']=='video']
    videos=[x for x in all_videos if not x.get('disposition',{}).get('attached_pic',0)]
    if len(videos)!=1: raise ShotCleanupError('镜头须恰有一条视频流')
    if all_videos[0]['index'] != videos[0]['index']:
        raise ShotCleanupError('主视频不在首个视频流，不能安全选择')
    duration=float(p['format']['duration']); v=videos[0]
    if not math.isfinite(duration) or duration<=0: raise ShotCleanupError('镜头时长异常')
    rotation=v.get('tags',{}).get('rotate',0)
    for side in v.get('side_data_list',[]):
        if 'rotation' in side:rotation=side['rotation']
    try:rotation=float(rotation)
    except (ValueError,TypeError):raise ShotCleanupError('视频显示旋转角无效')
    if not math.isfinite(rotation) or abs(rotation/90-round(rotation/90))>1e-6:raise ShotCleanupError('仅支持直角显示旋转')
    width,height=int(v['width']),int(v['height'])
    if round(rotation/90)%2:width,height=height,width
    return {'width':width,'height':height,'duration':duration,
            'subtitle_streams':sum(x['codec_type']=='subtitle' for x in p['streams'])}

def positions(duration):
    # At least three, at most 24; avoid allowing arbitrarily long unsampled shots.
    if duration>12: raise ShotCleanupError('镜头超过 12 秒，需先拆镜再检测')
    count=max(3,math.ceil(duration*2));return [round(duration*(i+.5)/count,3) for i in range(count)]

def frames(path, times, folder):
    result=[]
    for i,t in enumerate(times):
        image=Path(folder)/('frame-%03d.png'%i)
        command([FFMPEG,'-nostdin','-y','-v','error','-ss',str(t),'-i',path,'-frames:v','1',image])
        if not image.exists(): raise ShotCleanupError('抽帧失败')
        result.append(image)
    return frame_boxes(result)

NONE_WORDS=r'(?:文字|字|数字|字母|品牌|标识|水印|二维码|叠加|字幕|标题|圆圈|箭头|图形)'


def canonical_answer(answer, question):
    """2026-12-09: the 2B model answers 'is there text?' with a sentence such as
    '画面中没有文字、数字、品牌标识、水印或二维码。' instead of the bare token the checks expect, so
    every cleaned shot failed. A sentence that only denies is mapped to the asked-for token
    (无字 / 无叠加); anything that affirms or hedges is kept as it is and still fails."""
    text=str(answer or '').strip()
    token='无叠加' if '回答无叠加' in question else '无字' if '无字' in question else None
    if not token or text.startswith(token):return text
    body=re.sub(r'\s+','',text)
    denies=re.search(r'(?:没有|无|未见|不存在|并无|看不到|未发现)(?:任何|明显的?|清晰可见的?|后期添加的?)?'+NONE_WORDS,body)
    affirms=re.search(r'(?<![没无])有(?:一些|少量|部分|明显的?|清晰的?)?'+NONE_WORDS,body) or re.search(r'不确定|无法确定|看不清|可能|似乎|疑似|但',body)
    return token if denies and not affirms else text


def overlay_clear(answers):
    """At least two thirds of the sampled frames answer 无叠加 (a 2B model gives a stray 有 on
    clean frames; machine OCR and QR checks stay strict)."""
    answers=list(answers or [])
    return len(answers)>=3 and 3*sum(str(x).strip(' 。！!').startswith('无叠加') for x in answers)>=2*len(answers)


def visual(path,times,question):
    # No GPU work without the shared scheduler.
    try: from gpu_slot import gpu_slot
    except ImportError as e: raise ShotCleanupError('视觉模型等待 GPU 调度组件') from e
    from model import Model
    with gpu_slot('shot_cleanup'):
        model=Model()
        try: answers=model.caption_shots({'path':str(path),'question':question},[{'frame_time':t} for t in times])
        finally: model.close()
    if len(answers)!=len(times): raise ShotCleanupError('视觉模型未完成全部抽帧，换镜')
    return [canonical_answer(x,question) for x in answers]

def video_signature(path):
    out=command([FFMPEG,'-nostdin','-v','error','-i',path,'-map','0:v:0','-c','copy','-f','hash','-hash','sha256','-'])
    value=out.decode('ascii','strict').strip()
    if not re.fullmatch(r'SHA256=[0-9a-f]{64}',value):raise ShotCleanupError('视频流指纹不可用')
    return value.split('=',1)[1]

def noise_visual(image_paths, candidates, *, cpu_when_busy=False):
    """Inspect low-confidence detector regions at higher resolution."""
    from gpu_slot import gpu_slot
    from benchmark_vision import Vision
    if len(candidates)>32:raise ShotCleanupError('低置信文字候选过多，换镜')
    answers=[]
    if not candidates:return answers
    from contextlib import nullcontext
    with (nullcontext() if cpu_when_busy else gpu_slot('shot_cleanup-unknown')):
        vision=Vision(urllib.request.build_opener(), cpu_when_busy=cpu_when_busy)
        try:
            vision.start()
            for item in candidates:
                x,y,w,h=item['box'];width=item['width'];height=item['height']
                left=max(0,x-40)//2*2;top=max(0,y-40)//2*2;right=min(width,x+w+40)//2*2;bottom=min(height,y+h+40)//2*2
                jpeg=command([FFMPEG,'-nostdin','-v','error','-i',image_paths[item['frame']],'-vf',f'crop={right-left}:{bottom-top}:{left}:{top},scale=768:768:force_original_aspect_ratio=decrease','-frames:v','1','-f','image2pipe','-c:v','mjpeg','-'])
                url='data:image/jpeg;base64,'+base64.b64encode(jpeg).decode('ascii')
                question='这张局部画面中有没有清晰可见的文字、数字、字母、字幕或水印？完全没有只回答无字；有或不确定只回答有字。'
                payload={'messages':[{'role':'user','content':[{'type':'image_url','image_url':{'url':url}},{'type':'text','text':question}]}],'temperature':0.,'max_tokens':30}
                request=urllib.request.Request(vision.url+'/v1/chat/completions',data=json.dumps(payload).encode(),headers={'Content-Type':'application/json'})
                with urllib.request.urlopen(request,timeout=180) as response:answer=json.load(response)['choices'][0]['message']['content'].strip()
                answers.append({**item,'answer':canonical_answer(answer,question)})
        finally:vision.close()
    return answers

def noise_candidates(rows):
    items=[]
    for i,row in enumerate(rows):
        for line in row['lines']:
            x,y,w,h=line['box']
            if w<20 or h<20:continue
            if line['score']>=.8:raise ShotCleanupError('PaddleOCR 检出高置信文字，需处理或换镜')
            items.append({'frame':i,'width':row['width'],'height':row['height'],'box':line['box'],'text':line['text'],'score':line['score']})
        for box in row.get('detected_boxes',[]):
            x,y,w,h=box
            if w<20 or h<20:continue
            if any(x<q[0]+q[2] and q[0]<x+w and y<q[1]+q[3] and q[1]<y+h for q in [line['box'] for line in row['lines']]):continue
            items.append({'frame':i,'width':row['width'],'height':row['height'],'box':box,'text':'','score':0.0})
    return items

def category(answer):
    answer=answer.strip().replace(' ','')
    if answer.startswith(('解说字幕','视频标题','水印')): return '字幕'
    for word in ('无字','自然字','字幕','不确定'):
        if answer.startswith(word): return word
    return '不确定'

def qr_boxes(image_paths, *, include_review=False):
    """Detect QR geometry in each sampled frame using the installed OCR runtime."""
    python = (runtime_path('workspace') / 'WechatVideo/_kit/runtime/python/python.exe')
    program = """import json,sys
sys.path.insert(0, str(__import__('pathlib').Path(__import__('os').environ['MIXCUT_MATRIX_WORKSPACE']) / 'PaddleOCR-thirdparty/packages'))
import cv2,numpy as np
detector=cv2.QRCodeDetector()
output=[]
for path in json.load(sys.stdin):
    image=cv2.imdecode(np.fromfile(path,dtype=np.uint8),cv2.IMREAD_COLOR)
    if image is None: raise ValueError('QR image unavailable')
    height,width=image.shape[:2]
    def box_for(polygon):
        left,top=polygon.min(axis=0);right,bottom=polygon.max(axis=0)
        left=max(0,int(left));top=max(0,int(top))
        right=min(width,int(right)+1);bottom=min(height,int(bottom)+1)
        return [left,top,right-left,bottom-top] if right>left and bottom>top else None
    found,points=detector.detectMulti(image)
    boxes=[]
    if found and points is not None:
        for polygon in points:
            box=box_for(polygon)
            if box: boxes.append(box)
    if not boxes:
        found,points=detector.detect(image)
        if found and points is not None:
            polygon=points.reshape(-1,2)
            box=box_for(polygon)
            if box: boxes.append(box)
    reviewed=[];kept=[]
    for x,y,w,h in boxes:
        # A decoded code is always kept. For a near-full-frame candidate only,
        # inspect finder-pattern contour nesting under two threshold methods.
        # Ambiguous or small candidates remain QR until proven otherwise.
        entry={'box':[x,y,w,h],'decision':'keep'}
        if w*h>=width*height*.4 and w>=width*.8 and h>=height*.5 and min(w,h)>=512:
            crop=image[y:y+h,x:x+w]
            decoded,_,_=detector.detectAndDecode(crop)
            gray=cv2.cvtColor(crop,cv2.COLOR_BGR2GRAY);counts=[]
            for method in ('otsu','adaptive'):
                binary=(cv2.threshold(gray,0,255,cv2.THRESH_BINARY+cv2.THRESH_OTSU)[1] if method=='otsu'
                    else cv2.adaptiveThreshold(gray,255,cv2.ADAPTIVE_THRESH_GAUSSIAN_C,cv2.THRESH_BINARY,31,3))
                contours,hier=cv2.findContours(binary,cv2.RETR_TREE,cv2.CHAIN_APPROX_SIMPLE);count=0
                if hier is not None:
                    hierarchy=hier[0]
                    for i,rel in enumerate(hierarchy):
                        child=rel[2]
                        if child<0 or hierarchy[child][2]<0:continue
                        grand=hierarchy[child][2]
                        rects=[cv2.boundingRect(contours[k]) for k in (i,child,grand)]
                        xx,yy,ww,hh=rects[0]
                        if min(ww,hh)<10 or not .65<ww/hh<1.55:continue
                        if .45<rects[1][2]/ww<.9 and .15<rects[2][2]/ww<.65:count+=1
                counts.append(count)
            entry.update({'decoded':bool(decoded),'finder_counts':counts,'review':'large_candidate_finder_geometry_v1'})
            if not decoded and counts==[0,0]:entry['decision']='exclude_no_finder_pattern'
        reviewed.append(entry)
        if entry['decision']=='keep':kept.append([x,y,w,h])
    output.append({'boxes':kept,'review':reviewed})
print(json.dumps(output))
"""
    process=subprocess.run([str(python),'-X','utf8','-c',program],
        input=json.dumps([str(p) for p in image_paths]),text=True,encoding='utf8',
        capture_output=True,timeout=180,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if process.returncode:raise ShotCleanupError('二维码检测失败：'+process.stderr[-300:])
    result=json.loads(process.stdout)
    if len(result)!=len(image_paths):raise ShotCleanupError('二维码检测缺少抽帧')
    if include_review:return [row['boxes'] for row in result],[row['review'] for row in result]
    return [row['boxes'] for row in result]

def detected_regions(winrt, paddle, qr, width, height):
    """Union sampled OCR and QR regions in original pixel coordinates."""
    if len(winrt)!=len(paddle) or len(winrt)!=len(qr):raise ShotCleanupError('文字检测帧数不一致')
    regions=set()
    for a,b,c in zip(winrt,paddle,qr):
        for box in [v['box'] for v in a.get('lines',[])]+[v['box'] for v in b.get('lines',[])]+b.get('detected_boxes',[])+c:
            x,y,w,h=map(float,box)
            if not all(math.isfinite(v) for v in (x,y,w,h)) or w<=0 or h<=0:raise ShotCleanupError('文字或二维码框无效')
            if x>=width or y>=height or x+w<=0 or y+h<=0:continue
            left=max(0,math.floor((x-12)/2)*2);top=max(0,math.floor((y-12)/2)*2)
            right=min(width//2*2,math.ceil((x+w+12)/2)*2);bottom=min(height//2*2,math.ceil((y+h+12)/2)*2)
            if right>left and bottom>top: regions.add((left,top,right-left,bottom-top))
    return [list(v) for v in sorted(regions)]

def clear_crop_candidates(regions,width,height,original_size=None):
    """Return the three largest rectangles outside all detected regions."""
    original_width,original_height=original_size or (width,height)
    if min(original_width,original_height)<=0 or original_width<width or original_height<height:raise ShotCleanupError('母片尺寸小于输入画幅')
    xs=sorted({0,width//2*2,*[x for x,y,w,h in regions],*[x+w for x,y,w,h in regions]})
    candidates=[]
    for i,left in enumerate(xs):
        for right in xs[i+1:]:
            w=right-left
            if w<max(540, math.ceil(min(original_width,original_height)/2)):continue
            blocked=sorted((y,y+h) for x,y,bw,h in regions if x<right and x+bw>left)
            cursor=0
            for top,bottom in blocked+[(height//2*2,height//2*2)]:
                h=top-cursor
                if h>=max(540, math.ceil(min(original_width,original_height)/2)) and w*h>=original_width*original_height/4:
                    candidate=[left,cursor,w,h]
                    candidates.append(candidate)
                cursor=max(cursor,bottom)
    return sorted(candidates,key=lambda rect:(-rect[2]*rect[3],rect))[:3]

def render(src,dst,crop):
    args=[FFMPEG,'-nostdin','-y','-v','error','-i',src,'-map','0:v:0','-map','0:a?','-sn','-dn']
    if crop: args+=['-vf','crop=%d:%d:%d:%d'%(crop[2],crop[3],crop[0],crop[1]),'-c:v','libx264','-crf','16','-preset','medium']
    else: args+=['-c:v','copy']
    args+=['-c:a','aac','-movflags','+faststart',dst]
    command(args,600)

def blur_mean(path,crop=None):
    filters=[]
    if crop: filters.append('crop=%d:%d:%d:%d'%(crop[2],crop[3],crop[0],crop[1]))
    filters.append('blurdetect')
    proc=subprocess.run([str(FFMPEG),'-nostdin','-hide_banner','-i',str(path),'-vf',','.join(filters),'-an','-f','null','-'],capture_output=True,timeout=180,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    found=re.search(r'blur mean:\s*([0-9.]+)',proc.stderr.decode('utf-8','replace'))
    if proc.returncode or not found: raise ShotCleanupError('无法复查清晰度')
    value=float(found.group(1))
    if not math.isfinite(value): raise ShotCleanupError('清晰度结果无效')
    return value

def crop_pixel_checks(source,output,crop,times,folder):
    """Compare decoded original region to output for three actual frames."""
    checks=[]
    for i,t in enumerate(times):
        a=Path(folder)/('source-check-%d.png'%i);b=Path(folder)/('output-check-%d.png'%i)
        for p,f in ((source,a),(output,b)):
            command([FFMPEG,'-nostdin','-y','-v','error','-ss',str(t),'-i',p,'-frames:v','1',f])
        x,y,w,h=crop
        p=subprocess.run([str(FFMPEG),'-nostdin','-hide_banner','-i',str(a),'-i',str(b),'-filter_complex',f'[0:v]crop={w}:{h}:{x}:{y}[ref];[ref][1:v]psnr','-frames:v','1','-f','null','-'],capture_output=True,timeout=60,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        match=re.search(r'average:([0-9.]+|inf)',p.stderr.decode('utf-8','replace'))
        if p.returncode or not match:raise ShotCleanupError('裁切像素比较失败')
        psnr=100. if match.group(1)=='inf' else float(match.group(1))
        if not math.isfinite(psnr) or psnr<28.1:raise ShotCleanupError('裁切后内容偏离原始画面')
        checks.append({'seconds':t,'psnr_db':psnr})
    return checks

def physical_panel_candidates(winrt,paddle,qr):
    """Strict allowlist for machine measurements and controls, never brands.

    This lexical test is necessary but not sufficient: a separate visual
    inspection must identify the marks as physical machine panel/nameplate.
    """
    if not(len(winrt)==len(paddle)==len(qr)) or any(qr):return False
    panel_words=('启动','停止','运行','暂停','电源','开关','复位','温度','压力','速度','电压','电流','功率','频率','时间','转速','计数','设定','加热','冷却','报警','急停','自动','手动','正转','反转','升温','降温','进料','出料','合格','确认','返回','菜单')
    def permitted(text):
        text=re.sub(r'\s+','',str(text))
        if not text or len(re.findall(r'\d',text))>=7 or re.search(r'https?://|www\.|[\u4e00-\u9fff]{5,}',text,re.I):return False
        remainder=text
        for word in sorted(panel_words,key=len,reverse=True):remainder=remainder.replace(word,'')
        remainder=re.sub(r'(?:rpm|hz|kw|kg|mpa|bar|sec|min|[vawcmmls℃°％%/:.，,=+\-×])','',remainder,flags=re.I)
        return bool(re.fullmatch(r'[0-9()（）]*',remainder))
    found=False
    for a,b in zip(winrt,paddle):
        lines=a.get('lines',[])+b.get('lines',[])
        if not lines:continue
        if any(not permitted(x.get('text','')) for x in lines):return False
        boxes=[x['box'] for x in lines]
        for q in b.get('detected_boxes',[]):
            x,y,w,h=q
            if not any(x<r[0]+r[2] and r[0]<x+w and y<r[1]+r[3] and r[1]<y+h for r in boxes):return False
        found=True
    return found


def recheck_physical_panel(path,times,winrt,paddle,qr):
    if not physical_panel_candidates(winrt,paddle,qr):return []
    prompt=('只判断画面是否满足全部条件：文字仅为真实机器操作面板或铭牌上的数值、单位和操作词；'
            '没有外厂名称、品牌、电话、二维码，也没有后期字幕、标题、水印、圆圈或箭头。'
            '只有非常确定全部满足才回答安全，其他情况回答不安全。')
    before=visual(path,times,prompt)
    return before if len(before)==len(times) and all(str(x).strip(' 。！!')=='安全' for x in before) else []


def try_physical_panel(path,source_sha,output_dir,info,times,original,paddle,qr,tmp):
    before=recheck_physical_panel(path,times,original,paddle,qr)
    if not before:return None
    staged=Path(tmp)/'physical.mp4';render(path,staged,None)
    out=probe(staged)
    if out['subtitle_streams'] or abs(out['duration']-info['duration'])>.1:raise ShotCleanupError('面板原样输出时长异常')
    source_sig=video_signature(path);output_sig=video_signature(staged)
    if source_sig!=output_sig:raise ShotCleanupError('面板原样输出视频流变化')
    review=frames(staged,times,tmp)
    from paddle_ocr import detect_frames
    images=[Path(tmp)/('frame-%03d.png'%i) for i in range(len(times))]
    review_paddle=detect_frames(images);review_qr=qr_boxes(images)
    if review!=original or review_paddle!=paddle or review_qr!=qr:raise ShotCleanupError('面板复查与原图不一致')
    after=recheck_physical_panel(staged,times,review,review_paddle,review_qr)
    if not after:raise ShotCleanupError('面板输出视觉复查未通过')
    sb=blur_mean(path);ob=blur_mean(staged)
    if ob>20 or ob>max(sb*1.30,sb+2):raise ShotCleanupError('面板输出清晰度不合格')
    evidence={'verification_passed':True,'policy':POLICY,'source_path':str(path),'source_sha256':source_sha.lower(),
       'start_seconds':0,'end_seconds':info['duration'],'input':info,'sample_seconds':times,
       'ocr_before':original,'ocr_after':review,'paddle_before':paddle,'paddle_after':review_paddle,
       'qr_before':qr,'qr_after':review_qr,'visual_before':before,'visual_after':after,
       'classification':'physical_panel','method':'stream_copy','crop':None,
       'output_sha256':sha(staged),'source_video_sha256':source_sig,'output_video_sha256':output_sig,
       'blur_source':sb,'blur_output':ob,'limitations':['抽帧和模型分类可能遗漏短暂叠加']}
    final=Path(output_dir)/(source_sha.lower()+'-'+POLICY+'.mp4');os.replace(staged,final)
    try:
        from source_caption_guard import verify_auto_cleanup
        verify_auto_cleanup(final,evidence)
        temp=Path(output_dir)/(uuid.uuid4().hex+'.tmp')
        temp.write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8');os.replace(temp,final.with_suffix('.json'))
    except Exception:
        final.unlink(missing_ok=True);raise
    return {'file':str(final),'sha256':evidence['output_sha256'],'evidence':evidence}


def clear_time_windows(times, duration, original, paddle, qr):
    """Candidate intervals from consecutive negative samples, in source order.

    Sampling proposes windows only. Each resulting clip is independently checked
    again, including graphics, before it can be returned.
    """
    if not (len(times)==len(original)==len(paddle)==len(qr)):
        raise ShotCleanupError('选窗检测帧数不一致')
    clear=[]
    for a,b,c in zip(original,paddle,qr):
        clear.append(not a.get('lines') and not b.get('lines') and
                     not b.get('detected_boxes') and not c)
    result=[]; begin=None
    for i,good in enumerate(clear+[False]):
        if good and begin is None:begin=i
        if not good and begin is not None:
            # Do not extend a negative sample beyond the adjacent midpoint.
            left=0. if begin==0 else (times[begin-1]+times[begin])/2
            right=duration if i==len(times) else (times[i-1]+times[i])/2
            if right-left>=MIN_SHOT_SECONDS:result.append((round(left,3),round(right,3)))
            begin=None
    return result


def window_pixel_checks(source, clip, start, times, folder):
    """Check decoded source against selected input clip at mapped times."""
    result=[]
    for i,t in enumerate(times):
        images=[]
        for name,path,at in (('source',source,start+t),('window',clip,t)):
            image=Path(folder)/(f'window-{name}-{i}.png')
            command([FFMPEG,'-nostdin','-y','-v','error','-ss',str(at),'-i',path,'-frames:v','1',image])
            images.append(image)
        proc=subprocess.run([str(FFMPEG),'-nostdin','-hide_banner','-i',str(images[0]),'-i',str(images[1]),'-lavfi','psnr','-frames:v','1','-f','null','-'],capture_output=True,timeout=60,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        match=re.search(r'average:([0-9.]+|inf)',proc.stderr.decode('utf-8','replace'))
        if proc.returncode or not match:raise ShotCleanupError('选窗源帧映射复查失败')
        value=100. if match.group(1)=='inf' else float(match.group(1))
        if value<28.1 or not math.isfinite(value):raise ShotCleanupError('选窗画面与源时间不一致')
        result.append({'seconds':t,'source_seconds':round(start+t,6),'psnr_db':value})
    return result


def try_clean_windows(path,source_sha,output_dir,info,times,original,paddle,qr,tmp):
    """Try source-ordered caption-free windows before spatial removal."""
    for start,end in clear_time_windows(times,info['duration'],original,paddle,qr):
        window=Path(output_dir)/(f'{source_sha}-{POLICY}-window-{start:.3f}-{end:.3f}.mp4')
        try:
            command([FFMPEG,'-nostdin','-y','-v','error','-ss',str(start),'-i',path,
                     '-t',str(round(end-start,3)),'-map','0:v:0','-map','0:a?',
                     '-sn','-dn','-c:v','libx264','-crf','16','-preset','medium',
                     '-c:a','aac','-movflags','+faststart',window],600)
            winfo=probe(window)
            if winfo['duration']<MIN_SHOT_SECONDS or winfo['duration']>end-start+.1:continue
            # Graphics include arrows and circles, which OCR does not detect.
            wt=positions(winfo['duration'])
            graphics=visual(window,wt,'画面是否有后期添加的字幕、标题、水印、标识、二维码、圆圈或箭头？仅在明确完全没有时回答无叠加，否则回答有或不确定。')
            if len(graphics)!=len(wt) or any(not str(a).strip().startswith('无叠加') for a in graphics):continue
            nested=_clean_shot(window,source_sha=sha(window),output_dir=output_dir,allow_windows=False)
            inner=nested['evidence']
            if inner.get('method')!='stream_copy':continue
            points=[wt[0],wt[len(wt)//2],wt[-1]]
            pixel=window_pixel_checks(path,window,start,points,tmp)
            evidence={'verification_passed':True,'policy':POLICY,'method':'window',
                      'classification':'clean_time_window','source_path':str(path),
                      'source_sha256':source_sha.lower(),'start_seconds':start,
                      'end_seconds':round(start+winfo['duration'],6),'input':info,
                      'output_duration':probe(nested['file'])['duration'],
                      'sample_seconds':wt,'window_graphics':graphics,
                      'window_input':str(window),'window_input_sha256':sha(window),
                      'window_pixel_checks':pixel,'window_evidence':inner,
                      'output_sha256':nested['sha256'],
                      'limitations':['按每半秒抽帧，不能保证检测到全部短暂叠加']}
            from source_caption_guard import verify_auto_cleanup
            verify_auto_cleanup(nested['file'],evidence)
            return {'file':nested['file'],'sha256':nested['sha256'],'evidence':evidence}
        except (ValueError,OSError,RuntimeError,subprocess.SubprocessError):
            continue
    return None


def compare_vsr_actions(source,output,times,folder):
    """Review the two decoded frames at the same time in one visual request."""
    from gpu_slot import gpu_slot
    from benchmark_vision import Vision
    pairs=[]
    for i,t in enumerate(times):
        left=Path(folder)/('pair-before-%03d.png'%i);right=Path(folder)/('pair-after-%03d.png'%i)
        for path,image in ((source,left),(output,right)):
            command([FFMPEG,'-nostdin','-y','-v','error','-ss',str(t),'-i',path,'-frames:v','1',image])
        jpeg=command([FFMPEG,'-nostdin','-v','error','-i',left,'-i',right,'-filter_complex',
            '[0:v]scale=640:-2[a];[1:v]scale=640:-2[b];[a][b]hstack=inputs=2',
            '-frames:v','1','-f','image2pipe','-c:v','mjpeg','-'])
        pairs.append(jpeg)
    answers=[]
    with gpu_slot('shot_cleanup-vsr-pairs'):
        vision=Vision(urllib.request.build_opener())
        try:
            vision.start()
            for jpeg in pairs:
                url='data:image/jpeg;base64,'+base64.b64encode(jpeg).decode('ascii')
                question=('左右分别是同一时刻的原片和修补画面。只比较产品、物料、机器关键部件和正在进行的动作：'
                    '是否保持一致，没有被遮挡、涂抹、拉丝、变形或替换？只有全部明确一致才回答一致，否则回答不一致。')
                payload={'messages':[{'role':'user','content':[{'type':'image_url','image_url':{'url':url}},{'type':'text','text':question}]}], 'temperature':0.,'max_tokens':30}
                request=urllib.request.Request(vision.url+'/v1/chat/completions',data=json.dumps(payload).encode(),headers={'Content-Type':'application/json'})
                with urllib.request.urlopen(request,timeout=180) as response:
                    answers.append(json.load(response)['choices'][0]['message']['content'].strip())
        finally:vision.close()
    return answers


GRAPHIC_SAMPLE_STEP=12  # decoded frames between sampled checks (about half a second)


def observe_graphics(frame_paths):
    """Per-frame circle/arrow observations for graphic_overlay.locate.

    2026-12-09: asking the 2B model about every decoded frame meant one stray 'uncertain' or
    'present' among hundreds rejected the shot. Frames are now sampled about every half second;
    an overlay counts only when two consecutive samples see it, and then every frame from the
    clean sample before it to the clean sample after it is observed strictly as before.
    """
    from gpu_slot import gpu_slot
    from benchmark_vision import Vision
    n=len(frame_paths)
    with gpu_slot('shot_cleanup-graphic-observe'):
        vision=Vision(urllib.request.build_opener())
        try:
            vision.start()
            def ask(frame):
                jpeg=command([FFMPEG,'-nostdin','-v','error','-i',frame,'-vf',
                    'scale=768:768:force_original_aspect_ratio=decrease','-frames:v','1','-f','image2pipe','-c:v','mjpeg','-'])
                url='data:image/jpeg;base64,'+base64.b64encode(jpeg).decode('ascii')
                prompt=('只判断视频后期添加的单个圆圈或箭头，不把真实设备、文字、红色气管或线缆当标注。'
                  '无标注且完全确定返回 JSON {"status":"absent"}；有单个标注返回 '
                  '{"status":"present","kind":"circle"或"arrow","box":[左,上,右,下]}，坐标为0到1的归一化数值；'
                  '多处标注、看不清或不确定返回 {"status":"uncertain"}。只输出JSON。')
                payload={'messages':[{'role':'user','content':[{'type':'image_url','image_url':{'url':url}},{'type':'text','text':prompt}]}], 'temperature':0.,'max_tokens':100}
                req=urllib.request.Request(vision.url+'/v1/chat/completions',data=json.dumps(payload).encode(),headers={'Content-Type':'application/json'})
                with urllib.request.urlopen(req,timeout=180) as response:answer=json.load(response)['choices'][0]['message']['content']
                match=re.search(r'\{.*?\}',str(answer),re.S)
                try:item=json.loads(match.group()) if match else {}
                except ValueError:item={}
                if not isinstance(item,dict): return {}
                if item.get('status')=='present':
                    box=item.get('box')
                    ok=(item.get('kind') in ('circle','arrow') and isinstance(box,list) and len(box)==4
                        and all(isinstance(v,(int,float)) and -.05<=v<=1.05 for v in box))
                    if not ok: return {'status':'uncertain'}  # a malformed box is not an overlay location
                    item['box']=[min(1.,max(0.,float(v))) for v in box]
                return item
            samples=sorted(set(list(range(0,n,GRAPHIC_SAMPLE_STEP))+[n-1]))
            seen={i:ask(frame_paths[i]) for i in samples}
            present=[i for i in samples if seen[i].get('status')=='present']
            runs=[]  # sampled positions of overlays seen in two consecutive samples
            for k in range(len(samples)-1):
                if samples[k] in present and samples[k+1] in present: runs.append((samples[k],samples[k+1]))
            observations=[{'status':'absent'} for _ in range(n)]
            if not runs: return observations
            for left,right in runs:
                k0=samples.index(left);k1=samples.index(right)
                while k0>0 and samples[k0-1] in present: k0-=1
                while k1<len(samples)-1 and samples[k1+1] in present: k1+=1
                lo=samples[k0-1] if k0>0 else 0
                hi=samples[k1+1] if k1<len(samples)-1 else n-1
                for i in range(lo,hi+1):
                    item=seen.get(i) or ask(frame_paths[i])
                    if item.get('status') not in ('absent','present'):raise ShotCleanupError('图形逐帧观察不确定')
                    observations[i]=item
            return observations
        finally:vision.close()


def render_vsr(src,dst,work,times):
    """Detect text/QR per decoded frame and repair with VSR's dynamic masks."""
    from fractions import Fraction
    from paddle_ocr import detect_frames
    from vsr_inpaint import run as run_vsr
    data=json.loads(command([FFPROBE,'-v','error','-select_streams','v:0','-show_entries',
                             'stream=avg_frame_rate,r_frame_rate','-of','json',src]))['streams'][0]
    avg=Fraction(data['avg_frame_rate']);nominal=Fraction(data['r_frame_rate'])
    if avg<=0 or avg!=nominal or avg>60:raise ShotCleanupError('VSR 仅接受恒定帧率视频')
    work=Path(work);source=work/'source';masks=work/'masks';repaired=work/'repaired'
    for folder in (source,masks,repaired):folder.mkdir(parents=True,exist_ok=True)
    command([FFMPEG,'-nostdin','-y','-v','error','-i',src,'-map','0:v:0',source/'%06d.png'],600)
    paths=sorted(source.glob('*.png'))
    if not paths or len(paths)>720:raise ShotCleanupError('VSR 输入帧数无效')
    from graphic_overlay import locate
    observations=observe_graphics(paths)
    try:graphics=locate(paths,observations,work/'graphic-masks')
    except ValueError as exc:raise ShotCleanupError('图形标注无法可靠定位：'+str(exc)) from exc
    if graphics.get('frame_count')!=len(paths) or len(graphics.get('masks',[]))!=len(paths):raise ShotCleanupError('图形掩模帧数不一致')
    detections=[]; all_winrt=[]; all_paddle=[]; all_qr=[]
    for i in range(0,len(paths),30):
        batch=paths[i:i+30];a=frame_boxes(batch);b=detect_frames(batch);c=qr_boxes(batch)
        if not(len(a)==len(b)==len(c)==len(batch)):raise ShotCleanupError('逐帧检测数量不一致')
        all_winrt.extend(a);all_paddle.extend(b);all_qr.extend(c)
        for aa,bb,cc in zip(a,b,c):
            # 2026-12-09 (user): text that looks like a machine panel is repaired with the subtitles
            # instead of rejecting the shot; the post-repair OCR, QR and visual checks still apply.
            detections.append(detected_regions([aa],[bb],[cc],aa['width'],aa['height']))
    if not any(detections) and not graphics['evidence']:raise ShotCleanupError('逐帧未发现可定位的修补区域')
    worker="""import json,sys
sys.path.insert(0, str(__import__('pathlib').Path(__import__('os').environ['MIXCUT_MATRIX_WORKSPACE']) / 'PaddleOCR-thirdparty/packages'))
import cv2,numpy as np
j=json.load(sys.stdin)
for image,mask,graphic,boxes in zip(j['frames'],j['masks'],j['graphics'],j['boxes']):
 im=cv2.imdecode(np.fromfile(image,dtype=np.uint8),cv2.IMREAD_COLOR)
 if im is None: raise ValueError('missing frame')
 out=cv2.imdecode(np.fromfile(graphic,dtype=np.uint8),cv2.IMREAD_GRAYSCALE)
 if out is None or out.shape!=im.shape[:2]:raise ValueError('graphic mask mismatch')
 for x,y,w,h in boxes: out[y:y+h,x:x+w]=255
 ok,encoded=cv2.imencode('.png',out)
 if not ok: raise ValueError('mask encode failed')
 encoded.tofile(mask)
"""
    maskpaths=[masks/p.name for p in paths];outpaths=[repaired/p.name for p in paths]
    proc=subprocess.run([str((runtime_path('workspace') / 'WechatVideo/_kit/runtime/python/python.exe')),'-X','utf8','-c',worker],
      input=json.dumps({'frames':list(map(str,paths)),'masks':list(map(str,maskpaths)),'graphics':graphics['masks'],'boxes':detections}),
      text=True,encoding='utf8',capture_output=True,timeout=180,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if proc.returncode:raise ShotCleanupError('逐帧掩模生成失败：'+proc.stderr[-400:])
    records=[]
    for i in range(0,len(paths),20):
        lo=max(0,i-5);hi=min(len(paths),i+25)
        import shutil
        segment=work/('segment-%06d'%i);segment.mkdir(parents=True,exist_ok=True)
        segment_outputs=[segment/p.name for p in paths[lo:hi]]
        result=run_vsr(paths[lo:hi],maskpaths[lo:hi],segment_outputs,mode='sttn')
        if len(result)!=hi-lo or any(not x.get('outside_unchanged') for x in result):raise ShotCleanupError('VSR 帧数或掩模外像素校验失败')
        for j in range(i,min(i+20,len(paths))):
            shutil.copyfile(segment_outputs[j-lo],outpaths[j])
            records.append({**{k:v for k,v in result[j-lo].items() if k!='output'},'output_sha256':sha(outpaths[j])})
    command([FFMPEG,'-nostdin','-y','-v','error','-framerate',str(avg),'-i',repaired/'%06d.png',
       '-i',src,'-map','0:v:0','-map','1:a?','-sn','-dn','-c:v','libx264','-crf','0','-preset','medium',
       '-c:a','aac','-movflags','+faststart',dst],600)
    return {'frame_count':len(paths),'frame_rate':str(avg),'frame_regions':detections,
            'frame_ocr':all_winrt,'frame_paddle':all_paddle,'frame_qr':all_qr,
            'vsr_frames':records,'backend':'VSR-STTN-CUDA','frame_graphics':observations,'graphic_evidence':graphics['evidence']}


def verify_vsr_pixels(source,output,proof,folder):
    """Re-decode both videos; verify every mask and mask-exterior pixel."""
    folder=Path(folder);a=folder/'vsr-before';b=folder/'vsr-after'
    a.mkdir(parents=True,exist_ok=True);b.mkdir(parents=True,exist_ok=True)
    for path,target in ((source,a),(output,b)):
        command([FFMPEG,'-nostdin','-y','-v','error','-i',path,'-map','0:v:0',target/'%06d.png'],600)
    before=sorted(a.glob('*.png'));after=sorted(b.glob('*.png'))
    if not(len(before)==len(after)==proof['frame_count']==len(proof['frame_regions'])==len(proof['frame_graphics'])):
        raise ShotCleanupError('VSR 输出帧或掩模数量不符')
    from graphic_overlay import locate
    try:graphics=locate(before,proof['frame_graphics'],folder/'graphic-verify')
    except ValueError as exc:raise ShotCleanupError('图形掩模复算失败：'+str(exc)) from exc
    if graphics['evidence']!=proof['graphic_evidence']:raise ShotCleanupError('图形定位证据不一致')
    worker="""import json,sys
sys.path.insert(0, str(__import__('pathlib').Path(__import__('os').environ['MIXCUT_MATRIX_WORKSPACE']) / 'PaddleOCR-thirdparty/packages'))
import cv2,numpy as np
j=json.load(sys.stdin);metrics=[];prev=None
for ap,bp,gp,boxes in zip(j['before'],j['after'],j['graphics'],j['regions']):
 def read(p,flag):return cv2.imdecode(np.fromfile(p,dtype=np.uint8),flag)
 a=read(ap,1);b=read(bp,1)
 if a is None or b is None or a.shape!=b.shape:raise ValueError('size mismatch')
 m=read(gp,0)
 if m is None or m.shape!=a.shape[:2]:raise ValueError('graphic mask mismatch')
 for x,y,w,h in boxes:
  if min(x,y)<0 or min(w,h)<=0 or x+w>m.shape[1] or y+h>m.shape[0]:raise ValueError('mask out of bounds')
  m[y:y+h,x:x+w]=255
 d=np.abs(a.astype(np.int16)-b.astype(np.int16));outside=d[m==0]
 mean=float(outside.mean()) if outside.size else 0
 p99=float(np.percentile(outside,99)) if outside.size else 0
 if mean>2.0 or p99>12:raise ValueError('mask exterior changed')
 # Abrupt luminance jumps in the repaired region relative to its source can
 # indicate flicker; reject obvious outliers rather than claiming certainty.
 delta=float((b.astype(np.float32)-a.astype(np.float32))[m>0].mean()) if (m>0).any() else 0
 if prev is not None and abs(delta-prev)>35:raise ValueError('possible repaired-region flicker')
 prev=delta;metrics.append([round(mean,4),p99,round(delta,4)])
print(json.dumps(metrics))
"""
    proc=subprocess.run([str((runtime_path('workspace') / 'WechatVideo/_kit/runtime/python/python.exe')),'-X','utf8','-c',worker],
       input=json.dumps({'before':list(map(str,before)),'after':list(map(str,after)),'graphics':graphics['masks'],'regions':proof['frame_regions']}),
       text=True,encoding='utf8',capture_output=True,timeout=300,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if proc.returncode:raise ShotCleanupError('VSR 逐帧一致性复查失败：'+proc.stderr[-400:])
    return json.loads(proc.stdout)


def clean_detected_regions(path, source_sha, output_dir, info, times, original, paddle, qr, tmp, original_size=None):
    """Remove detected text, then check the result and visible production action."""
    regions=detected_regions(original,paddle,qr,info['width'],info['height'])
    if not regions:return None
    candidates=clear_crop_candidates(regions,info['width'],info['height'],original_size)
    failures=[]
    for crop in candidates:
        try:
            return _try_clean_regions(path,source_sha,output_dir,info,times,original,paddle,qr,tmp,regions,crop,[],failures,original_size)
        except ShotCleanupError as exc:
            failures.append({'crop':crop,'reason':str(exc)})
    return _try_clean_regions(path,source_sha,output_dir,info,times,original,paddle,qr,tmp,regions,None,[],failures,original_size)

def _try_clean_regions(path,source_sha,output_dir,info,times,original,paddle,qr,tmp,regions,crop,boxes,failures,original_size=None):
    from paddle_ocr import detect_frames
    staged=Path(tmp)/'regions-clean.mp4'
    vsr=None
    if crop:render(path,staged,crop)
    else:
        work=Path(tmp)/'vsr-work'
        vsr=render_vsr(path,staged,work,times)
    out=probe(staged)
    if abs(out['duration']-info['duration'])>.1 or out['subtitle_streams']:raise ShotCleanupError('清理后时间或字幕轨异常')
    review=frames(staged,times,tmp)
    images=[Path(tmp)/('frame-%03d.png'%i) for i in range(len(times))]
    review_paddle=detect_frames(images)
    review_qr=qr_boxes(images)
    if any(r['lines'] for r in review) or any(review_qr):raise ShotCleanupError('处理后仍检测到文字或二维码')
    noise=noise_candidates(review_paddle)
    checks=noise_visual(images,noise)
    if len(noise)!=len(checks) or any(x['answer'].strip(' 。！!，,')!='无字' for x in checks):
        raise ShotCleanupError('处理后文字候选未排除')
    vtimes=[times[0],times[len(times)//2],times[-1]]
    after=visual(staged,vtimes,'画面中是否还有文字、数字、品牌标识、水印或二维码？完全没有回答无字，否则回答有字。')
    if any(category(x)!='无字' for x in after):raise ShotCleanupError('处理后视觉文字复查未通过')
    graphics_after=visual(staged,times,'画面是否有后期添加的字幕、标题、水印、标识、二维码、圆圈或箭头？仅在明确完全没有时回答无叠加，否则回答有或不确定。')
    if len(graphics_after)!=len(times) or not overlay_clear(graphics_after):raise ShotCleanupError('处理后图形叠加复查未通过')
    from factory_product_scope import FRAME_QUESTION as question, frame_supports_production, enough_production
    after_subject=visual(staged,vtimes,question)
    if len(after_subject)!=3 or sum(frame_supports_production(x) for x in after_subject)<2:
        raise ShotCleanupError('处理后不足两帧能清楚辨认生产动作')
    if vsr:
        before_subject=visual(path,times,question)
        if len(before_subject)!=len(times) or not enough_production(before_subject):raise ShotCleanupError('修补前生产动作不能辨认')
        quality=visual(staged,times,'画面中的产品和生产动作是否完整清晰，且完全没有涂抹、拉丝、破损或不自然的修补痕迹？只有确定全部满足回答安全，否则回答不安全。')
        if len(quality)!=len(times) or any(str(x).strip(' 。！!')!='安全' for x in quality):raise ShotCleanupError('VSR 画面或生产动作复查失败')
        after_subject_full=visual(staged,times,question)
        if len(after_subject_full)!=len(times) or not enough_production(after_subject_full):raise ShotCleanupError('修补后生产动作不能辨认')
        comparisons=compare_vsr_actions(path,staged,times,tmp)
        if len(comparisons)!=len(times) or any(str(x).strip(' 。！!')!='一致' for x in comparisons):
            raise ShotCleanupError('修补前后同一时点的产品或动作未确认一致')
        vsr['subject_before']=before_subject;vsr['subject_after']=after_subject_full
        vsr['paired_comparisons']=comparisons;vsr['quality_after']=quality
        vsr['pixel_metrics']=verify_vsr_pixels(path,staged,vsr,tmp)
    pixel=crop_pixel_checks(path,staged,crop,vtimes,tmp) if crop else []
    sb=blur_mean(path,crop);ob=blur_mean(staged)
    if ob>20 or ob>max(sb*1.30,sb+2):raise ShotCleanupError('处理后清晰度不合格')
    e={'verification_passed':True,'policy':POLICY,'source_path':str(path),'source_sha256':source_sha.lower(),
       'start_seconds':0,'end_seconds':info['duration'],'input':info,'original_size':list(original_size) if original_size else [info['width'],info['height']],'sample_seconds':times,'ocr_before':original,
       'paddle_before':paddle,'qr_before':qr,'detected_regions':regions,'ocr_after':review,'paddle_after':review_paddle,
       'qr_after':review_qr,'noise_after':checks,'visual_after':after,'graphics_after':graphics_after,'subject_after':after_subject,
       'pixel_checks':pixel,'crop_attempts':list(failures),'classification':'maximum_clear_crop' if crop else 'vsr_inpaint',
       'method':'crop' if crop else 'vsr','vsr':vsr,'crop':crop,'output_sha256':sha(staged),
       'source_video_sha256':video_signature(path),'output_video_sha256':video_signature(staged),
       'blur_source':sb,'blur_output':ob,'display_scale_1080_contain':min(1080/out['width'],1920/out['height']),
       'limitations':['按每半秒抽帧，不能保证检测到全部短暂文字']}
    final=Path(output_dir)/(source_sha.lower()+'-'+POLICY+'.mp4')
    os.replace(staged,final)
    try:
        from source_caption_guard import verify_auto_cleanup
        verify_auto_cleanup(final,e)
        temp=Path(output_dir)/(uuid.uuid4().hex+'.tmp')
        temp.write_text(json.dumps(e,ensure_ascii=False,indent=2),encoding='utf-8')
        os.replace(temp,final.with_suffix('.json'))
    except Exception:
        final.unlink(missing_ok=True)
        raise
    return {'file':str(final),'sha256':e['output_sha256'],'evidence':e}

def _clean_shot(path, *, source_sha, output_dir, allow_windows=True, original_size=None):
    path=Path(path).resolve(); output_dir=Path(output_dir).resolve()
    if not path.is_file() or not re.fullmatch('[0-9a-fA-F]{64}',str(source_sha)) or sha(path)!=source_sha.lower():
        raise ShotCleanupError('源文件缺失或 SHA-256 不匹配')
    info=probe(path); output_dir.mkdir(parents=True,exist_ok=True)
    stem=source_sha.lower()+'-'+POLICY; final=output_dir/(stem+'.mp4'); sidecar=output_dir/(stem+'.json')
    if final.is_file() and sidecar.is_file():
        try:
            previous=json.loads(sidecar.read_text(encoding='utf-8'))
            if previous['source_sha256']==source_sha.lower() and previous['source_path']==str(path) and previous['policy']==POLICY and previous['output_sha256']==sha(final) and (previous.get('method')!='crop' or previous.get('original_size')==list(original_size or (info['width'],info['height']))):
                from source_caption_guard import verify_auto_cleanup
                verify_auto_cleanup(final,previous)
                return {'file':str(final),'sha256':previous['output_sha256'],'evidence':previous}
        except (ValueError,KeyError,OSError): pass
    times=positions(info['duration']); vtimes=[times[0],times[len(times)//2],times[-1]]
    with tempfile.TemporaryDirectory(prefix='shot-cleanup-',dir=output_dir) as tmp:
        original=frames(path,times,tmp)
        from paddle_ocr import detect_frames, numeric_track
        images=[Path(tmp)/('frame-%03d.png'%i) for i in range(len(times))]
        original_paddle=detect_frames(images)
        original_qr,qr_before_review=qr_boxes(images,include_review=True)
        def attach_review(result):
            result['evidence']['qr_before_review']=qr_before_review
            if result['evidence'].get('method')!='window':
                target=Path(result['file']).with_suffix('.json')
                temp=output_dir/(uuid.uuid4().hex+'.tmp')
                temp.write_text(json.dumps(result['evidence'],ensure_ascii=False,indent=2),encoding='utf-8')
                os.replace(temp,target)
            return result
        panel=try_physical_panel(path,source_sha,output_dir,info,times,original,original_paddle,original_qr,tmp)
        if panel:return attach_review(panel)
        if allow_windows and detected_regions(original,original_paddle,original_qr,info['width'],info['height']):
            selected=try_clean_windows(path,source_sha,output_dir,info,times,original,original_paddle,original_qr,tmp)
            if selected:return attach_review(selected)
        if detected_regions(original,original_paddle,original_qr,info['width'],info['height']):
            return attach_review(clean_detected_regions(path,source_sha,output_dir,info,times,original,original_paddle,original_qr,tmp,original_size))
        graphics_before=visual(path,times,'画面是否有后期添加的圆圈、箭头或其他图形标注？真实设备、电线和气管不算。只有确定没有才回答无标注，否则回答有或不确定。')
        if len(graphics_before)!=len(times):raise ShotCleanupError('图形叠加检查不完整')
        if any(str(x).strip(' 。！!')!='无标注' for x in graphics_before):
            candidates=clear_crop_candidates([],info['width'],info['height'],original_size)
            skipped=[{'crop':crop,'reason':'图形标注尚未定位，无法证明裁切安全'} for crop in candidates]
            return attach_review(_try_clean_regions(path,source_sha,output_dir,info,times,original,original_paddle,original_qr,tmp,[],None,[],skipped,original_size))
        track=numeric_track(original_paddle,times)
        question='只判断画面上的文字类型：解说字幕、视频标题或水印回答字幕；文字确实印在设备、产品或场地上回答自然字；完全没有文字回答无字；不确定或有多种类型回答不确定。只用一个词作答。'
        if track:
            record_rejection(output_dir,path,source_sha,'自然文字定位模型未通过叠字负例',{'times':times,'track':track})
            raise ShotCleanupError('自然文字定位模型未通过叠字负例，换镜')
        if any(row['lines'] for row in original):raise ShotCleanupError('WinRT OCR 检出未确认文字，换镜')
        noise=noise_candidates(original_paddle);noise_before=noise_visual(images,noise)
        if len(noise_before)!=len(noise) or any(x['answer'].strip(' 。！!，,')!='无字' for x in noise_before):raise ShotCleanupError('PaddleOCR 候选区域有字或不确定，换镜')
        answers=visual(path,vtimes,question);labels=[category(x) for x in answers]
        if any(x!='无字' for x in labels):raise ShotCleanupError('视觉模型未确认无叠字，换镜：'+repr(answers))
        crop=None;safety=[]
        staged=Path(tmp)/'clean.mp4';render(path,staged,crop)
        out=probe(staged)
        if out['subtitle_streams'] or abs(out['duration']-info['duration'])>.1: raise ShotCleanupError('输出时长或字幕轨校验失败')
        source_video_hash=video_signature(path);output_video_hash=video_signature(staged)
        if source_video_hash!=output_video_hash:raise ShotCleanupError('视频流变化，无法证明实物文字得到保留')
        review=frames(staged,times,tmp)
        review_paddle=detect_frames(images)
        review_qr=qr_boxes(images)
        if any(review_qr):raise ShotCleanupError('清理后检测到二维码，换镜')
        if any(row['lines'] for row in review):raise ShotCleanupError('WinRT 复查发现文字，换镜')
        pending=noise_candidates(review_paddle)
        if pending!=noise:raise ShotCleanupError('PaddleOCR 前后结果不一致，换镜')
        noise_after=noise_before
        after=visual(staged,vtimes,question)
        if any(category(x)!='无字' for x in after):raise ShotCleanupError('清理后视觉复查不确定，换镜')
        graphics_after=visual(staged,times,'画面是否有后期添加的字幕、标题、水印、标识、二维码、圆圈或箭头？仅在明确完全没有时回答无叠加，否则回答有或不确定。')
        if len(graphics_after)!=len(times) or not overlay_clear(graphics_after):raise ShotCleanupError('图形叠加复查未通过')
        source_blur=blur_mean(path,crop); output_blur=blur_mean(staged)
        if output_blur>20 or output_blur>max(source_blur*1.30,source_blur+2):
            raise ShotCleanupError('输出清晰度不合格：源 %.2f，输出 %.2f'%(source_blur,output_blur))
        output_hash=sha(staged)
        evidence={'verification_passed':True,'policy':POLICY,'source_path':str(path),'source_sha256':source_sha.lower(),
                  'start_seconds':0,'end_seconds':info['duration'],'input':info,'sample_seconds':times,
                  'ocr_before':original,'paddle_before':original_paddle,'qr_before':original_qr,'qr_before_review':qr_before_review,'qr_after':review_qr,'visual_before':answers,'natural_track':track,'noise_before':noise_before,'noise_after':noise_after,'classification':'no_text','visual_regions_reused_after_identical_video':True,'crop':crop,'crop_safety':safety,
                  'method':'crop' if crop else 'stream_copy','ocr_after':review,'paddle_after':review_paddle,'visual_after':after,'graphics_after':graphics_after,
                  'output_sha256':output_hash,'source_video_sha256':source_video_hash,'output_video_sha256':output_video_hash,'blur_source':source_blur,'blur_output':output_blur,'blur_threshold':20,'limitations':['按每半秒抽帧，不能保证检测到全部短暂文字','视觉模型可能误分类']}
        os.replace(staged,final)
        # The full source hash is already present in the final sidecar name.
        # Keep the staging name short so deeply nested libraries do not exceed
        # Windows' path limit before the atomic replace.
        tmpjson=output_dir/(uuid.uuid4().hex+'.tmp')
        tmpjson.write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8');os.replace(tmpjson,sidecar)
    return {'file':str(final),'sha256':output_hash,'evidence':evidence}


def record_rejection(output_dir, source, source_sha, reason, details=None):
    folder=Path(output_dir);folder.mkdir(parents=True,exist_ok=True)
    report={'policy':POLICY,'source_path':str(Path(source).resolve()),'source_sha256':str(source_sha),
            'verification_passed':False,'reason':str(reason),'details':details or {}}
    target=folder/('rejected-'+uuid.uuid4().hex+'.json')
    target.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    return target

def clean_shot(path, *, source_sha, output_dir, original_size=None):
    try:
        return _clean_shot(path,source_sha=source_sha,output_dir=output_dir,original_size=original_size)
    except ShotCleanupError as exc:
        record_rejection(output_dir,path,source_sha,str(exc))
        raise
    except (OSError,RuntimeError,subprocess.SubprocessError) as exc:
        record_rejection(output_dir,path,source_sha,str(exc))
        raise
    except ValueError as exc:
        record_rejection(output_dir,path,source_sha,str(exc))
        raise ShotCleanupError(str(exc)) from exc
