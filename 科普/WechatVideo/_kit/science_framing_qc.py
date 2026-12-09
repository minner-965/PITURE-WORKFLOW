"""Factory-footage framing checks for new science productions."""
from pathlib import Path
import json,re,subprocess
import numpy as np
from science_history import PROBE

CANVAS=(1080,1920)
# Subtitle ASS bottom baseline 1700, two 76px lines plus outline and line spacing.
CAPTION_SAFE=(0,1480,1080,220)
LOGO_SAFE=(50,55,220,180)

def intersects(a,b):
    x,y,w,h=a;X,Y,W,H=b
    return x<X+W and X<x+w and y<Y+H and Y<y+h

def validate_frame(ep,shot):
    spec=shot.get('footageFrame')
    if not isinstance(spec,dict):raise ValueError('实拍镜缺少 footageFrame 构图声明：'+shot['id'])
    rect=spec.get('rect');title=spec.get('titleRect')
    for name,value in (('画面框',rect),('标题',title)):
        if not isinstance(value,list) or len(value)!=4 or any(not isinstance(x,(int,float)) or isinstance(x,bool) for x in value):raise ValueError(name+'坐标无效：'+shot['id'])
        x,y,w,h=value
        if x<0 or y<0 or w<=0 or h<=0 or x+w>1080 or y+h>1920:raise ValueError(name+'超出画布：'+shot['id'])
    x,y,w,h=rect
    if not .78<=w/1080<=.92:raise ValueError('实拍画框宽度须约为画宽 85%：'+shot['id'])
    if y+h>CAPTION_SAFE[1] or intersects(rect,CAPTION_SAFE) or intersects(rect,LOGO_SAFE) or intersects(rect,title):raise ValueError('实拍画框与字幕、商标或标题区重叠：'+shot['id'])
    title_text=spec.get('title')
    if not isinstance(title_text,str) or not 1<=len(title_text.strip())<=24:raise ValueError('实拍画框须填写短标题：'+shot['id'])
    if title[1]+title[3]>y:raise ValueError('实拍短标题须在画框上方：'+shot['id'])
    if not isinstance(spec.get('borderPx'),(int,float)) or not 1<=spec['borderPx']<=12 or not isinstance(spec.get('cornerRadiusPx'),(int,float)) or not 4<=spec['cornerRadiusPx']<=80:raise ValueError('实拍画框须采用细边与圆角：'+shot['id'])
    if spec.get('fit') not in ('cover','contain'):raise ValueError('实拍需保持原素材比例：'+shot['id'])
    src=(Path(ep)/str(spec.get('source',''))).resolve(); base=Path(ep).resolve()
    if not src.is_relative_to(base) or not src.is_file():raise ValueError('实拍原素材不存在：'+shot['id'])
    info=json.loads(subprocess.check_output([str(PROBE),'-v','error','-select_streams','v:0','-show_entries','stream=width,height,sample_aspect_ratio','-of','json',str(src)]))['streams'][0]
    if int(info.get('width',0))<=0 or int(info.get('height',0))<=0:raise ValueError('无法核对实拍原片宽高：'+shot['id'])
    code_path=Path(ep)/shot['source'];files=[code_path] if code_path.is_file() else list(code_path.rglob('*'))
    code='\n'.join(p.read_text('utf8',errors='ignore') for p in files if p.is_file() and p.suffix.lower() in ('.html','.css','.jsx','.tsx','.js','.ts') and p.name!='gsap.min.js')
    if not re.search(r'(?i)object[-_]?fit\s*[:=]\s*[\"\']?'+spec['fit'],code) or re.search(r'(?i)object[-_]?fit\s*[:=]\s*[\"\']?fill',code):raise ValueError('源码未验证保持比例的 cover/contain 显示：'+shot['id'])
    if not re.search(r'(?i)border[-_]?radius|borderRadius|rx\s*=',code) or not re.search(r'(?i)border\s*:|borderWidth|stroke-width|strokeWidth',code):raise ValueError('源码缺少细边或圆角实现：'+shot['id'])
    if title_text not in code:raise ValueError('实拍短标题与源码不一致：'+shot['id'])
    if src.name not in code:raise ValueError('实拍源码未引用声明的原素材：'+shot['id'])
    return dict(rect=rect,titleRect=title,title=title_text,fit=spec['fit'],borderPx=spec['borderPx'],cornerRadiusPx=spec['cornerRadiusPx'],source=str(src),sourceDimensions=[info['width'],info['height']],sourceSampleAspect=info.get('sample_aspect_ratio'))

def audit_pixels(frame_list,rect,title_rect):
    # The decoded images are 180x320. Verify that actual vertical margins are
    # a consistent flat colour and the video region contains image detail.
    x,y,w,h=(round(v/6) for v in rect)
    tx,ty,tw,th=(round(v/6) for v in title_rect)
    results=[]
    for frame in frame_list:
        ya=y+min(10,h//6);yb=y+h-min(10,h//6)
        left=frame[ya:yb,2:max(3,x-2)];right=frame[ya:yb,min(177,x+w+2):178]
        if not left.size or not right.size:return dict(passed=False,reason='画框两侧没有留白',frames=[])
        def spread(region):
            median=np.median(region,axis=(0,1));dist=np.mean(np.abs(region.astype(float)-median),axis=2)
            return float(np.percentile(dist,90)),median
        ld,lc=spread(left);rd,rc=spread(right)
        top=frame[max(0,y-4):max(0,y-2),x+5:x+w-5]
        bottom=frame[min(frame.shape[0],y+h+2):min(frame.shape[0],y+h+4),x+5:x+w-5]
        if not top.size or not bottom.size:return dict(passed=False,reason='画框上下没有留白',frames=[])
        td=float(np.percentile(np.mean(np.abs(top.astype(float)-lc),axis=2),90))
        bd=float(np.percentile(np.mean(np.abs(bottom.astype(float)-lc),axis=2),90))
        inner=frame[y+6:y+h-6,x+6:x+w-6]
        detail=float(np.mean(np.std(inner,axis=(0,1)))) if inner.size else 0
        corner_positions=((y,x),(y,min(frame.shape[1]-1,x+w)),(min(frame.shape[0]-1,y+h),x),(min(frame.shape[0]-1,y+h),min(frame.shape[1]-1,x+w)))
        cornerDiff=[round(float(np.mean(np.abs(frame[cy,cx].astype(float)-lc))),2) for cy,cx in corner_positions]
        border=frame[ya:yb,x:min(x+1,frame.shape[1])]
        borderContrast=float(np.mean(np.abs(np.median(border,axis=(0,1))-lc))) if border.size else 0
        title=frame[ty:ty+th,tx:tx+tw]
        titleContrast=float(np.percentile(np.mean(np.abs(title.astype(float)-np.median(title,axis=(0,1))),axis=2),98)) if title.size else 0
        results.append(dict(cornerDiff=cornerDiff,titleContrast=round(titleContrast,2),borderContrast=round(borderContrast,2),topP90=round(td,2),bottomP90=round(bd,2),leftP90=round(ld,2),rightP90=round(rd,2),backgroundDifference=round(float(np.mean(np.abs(lc-rc))),2),insideDetail=round(detail,2)))
    interiors=[frame[y+6:y+h-6,x+6:x+w-6].astype(np.float32) for frame in frame_list]
    motion=[round(float(np.mean(np.abs(b-a))),2) for a,b in zip(interiors,interiors[1:])]
    passed=bool(results) and bool(motion) and max(motion)>=2 and all(r['leftP90']<=8 and r['rightP90']<=8 and r['topP90']<=8 and r['bottomP90']<=8 and r['backgroundDifference']<=8 and r['insideDetail']>=5 and r['titleContrast']>=12 and r['borderContrast']>=10 and max(r['cornerDiff'])<=15 for r in results)
    return dict(passed=passed,frames=results,insideMotion=motion,actionRequiresHumanReview=True,reason='' if passed else '解码画面未形成指定框与两侧纯色留白')
