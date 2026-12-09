"""Conservative graphic masks from verified before/after appearance changes.

The caller supplies per-frame visual observations; this module never decides
that a physical red object is an overlay merely because of its colour.
"""
import json, os, subprocess
from pathlib import Path
PYTHON = Path(os.environ.get('MIXCUT_VSR_PYTHON') or 'D:/AnimateSwap/ComfyUI/python_embeded/python.exe')

def locate(frames, observations, mask_dir):
    """Return per-frame masks/evidence, or reject if any observation is unproved.

    observations: {'status':'present','kind':'circle'|'arrow','box':[x0,y0,x1,y1]}
    with normalized xyxy; otherwise {'status':'absent'} or 'uncertain'.
    'absent' must mean a visual model positively established no graphics.
    Each appearance needs adjacent clean references on both sides with a
    consistent background. Geometry and continuity are checked on each frame.
    """
    if not frames or len(frames)!=len(observations): raise ValueError('frame/observation count mismatch')
    payload={'frames':list(map(str,frames)),'observations':observations,'mask_dir':str(mask_dir)}
    p=subprocess.run([str(PYTHON),'-X','utf8',str(Path(__file__).resolve()),'--worker'],input=json.dumps(payload),text=True,encoding='utf8',capture_output=True,timeout=300,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if p.returncode: raise ValueError('图形定位拒收: '+p.stderr[-1200:])
    return json.loads(p.stdout)

def worker(job):
    import cv2,numpy as np
    from PIL import Image
    frames=[np.array(Image.open(x).convert('RGB')) for x in job['frames']]
    obs=job['observations']; h,w=frames[0].shape[:2]
    if any(f.shape!=(h,w,3) for f in frames): raise ValueError('dimensions differ')
    if any(o.get('status') not in ('present','absent') for o in obs): raise ValueError('uncertain visual observation')
    masks=[np.zeros((h,w),np.uint8) for _ in frames]; evidence=[]; n=len(frames); i=0
    while i<n:
        if obs[i]['status']=='absent': i+=1;continue
        start=i
        while i<n and obs[i]['status']=='present': i+=1
        end=i-1
        if end-start+1<2 or start==0 or end==n-1: raise ValueError('annotation interval lacks continuity or adjacent clean references')
        before=start-1; after=end+1
        if obs[before]['status']!='absent' or obs[after]['status']!='absent': raise ValueError('missing clean references')
        for k in range(start,end+1):
            o=obs[k];box=o.get('box');kind=o.get('kind')
            if kind not in ('circle','arrow') or not isinstance(box,list) or len(box)!=4 or not all(isinstance(v,(int,float)) and 0<=v<=1 for v in box): raise ValueError('invalid visual box or kind')
            x0,y0,x1,y1=int(box[0]*w),int(box[1]*h),int(np.ceil(box[2]*w)),int(np.ceil(box[3]*h))
            if x0>=x1 or y0>=y1 or (x1-x0)*(y1-y0) > .20*w*h: raise ValueError('invalid or oversized box')
            # Reliable clean plates on both sides and limited scene movement are essential.
            a=frames[before].astype(np.int16);b=frames[after].astype(np.int16);cur=frames[k].astype(np.int16)
            stable=np.max(np.abs(a-b),axis=2)
            if float((stable>18).mean())>.05 or float((stable[y0:y1,x0:x1]>18).mean())>.05: raise ValueError('clean references disagree or scene moves')
            delta1=np.max(np.abs(cur-a),axis=2);delta2=np.max(np.abs(cur-b),axis=2)
            outer=np.ones((h,w),bool);outer[y0:y1,x0:x1]=False
            if float((np.minimum(delta1,delta2)[outer]>25).mean())>.05: raise ValueError('scene changed outside candidate')
            delta=(np.minimum(delta1,delta2)>35).astype('uint8')*255
            hsv=cv2.cvtColor(frames[k],cv2.COLOR_RGB2HSV)
            vivid=(hsv[:,:,1]>145)&(hsv[:,:,2]>135)
            delta[~vivid]=0; delta[:y0]=0;delta[y1:]=0;delta[:,:x0]=0;delta[:,x1:]=0
            count,labels,stats,_=cv2.connectedComponentsWithStats(delta,8)
            comps=[(int(stats[j,cv2.CC_STAT_AREA]),j) for j in range(1,count) if stats[j,cv2.CC_STAT_AREA]>=24]
            if not comps: raise ValueError('no clear vivid graphic component')
            _,lab=max(comps);component=(labels==lab).astype('uint8')*255
            contours,_=cv2.findContours(component,cv2.RETR_CCOMP,cv2.CHAIN_APPROX_SIMPLE)
            x,y,cw,ch=cv2.boundingRect(component); extent=float(component.sum()/255)/(cw*ch)
            if cw<15 or ch<15 or extent>.65: raise ValueError('candidate geometry inconsistent')
            if kind=='circle':
                num,_,stats2,_=cv2.connectedComponentsWithStats((component==0).astype('uint8'),8)
                holes=[int(stats2[j,cv2.CC_STAT_AREA]) for j in range(1,num) if stats2[j,cv2.CC_STAT_LEFT]>x and stats2[j,cv2.CC_STAT_TOP]>y and stats2[j,cv2.CC_STAT_LEFT]+stats2[j,cv2.CC_STAT_WIDTH]<x+cw and stats2[j,cv2.CC_STAT_TOP]+stats2[j,cv2.CC_STAT_HEIGHT]<y+ch]
                if not holes or max(holes)<.15*cw*ch or not .45<cw/ch<2.2: raise ValueError('circle geometry not confirmed')
            else:
                # A line plus a triangular head has a concave non-trivial outline.
                contour=max(contours,key=cv2.contourArea); hull=cv2.convexHull(contour)
                if cv2.contourArea(hull)<50 or cv2.contourArea(contour)/cv2.contourArea(hull)>.80: raise ValueError('arrow geometry not confirmed')
            masks[k]=cv2.dilate(component,cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(7,7)))
            evidence.append({'frame':k,'kind':kind,'candidate_box':box,'pixels':int((masks[k]>0).sum()),'reference_frames':[before,after]})
        for k in range(start+1,end+1):
            intersection=np.logical_and(masks[k-1]>0,masks[k]>0).sum(); union=np.logical_or(masks[k-1]>0,masks[k]>0).sum()
            if not union or intersection/union<.35: raise ValueError('graphic lacks adjacent-frame continuity')
    out=Path(job['mask_dir']);out.mkdir(parents=True,exist_ok=True);paths=[]
    for k,m in enumerate(masks):
        p=out/('%06d.png'%k);Image.fromarray(m).save(p);paths.append(str(p))
    return {'masks':paths,'evidence':evidence,'frame_count':n}

if __name__=='__main__':
    import sys
    if '--worker' in sys.argv: print(json.dumps(worker(json.load(sys.stdin)),ensure_ascii=False))
