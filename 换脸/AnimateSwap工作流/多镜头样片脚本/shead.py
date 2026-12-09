# shead.py TAG=fullframe.mp4 ... : SCAIL-2 second pass on the enlarged head-and-shoulders of its own full-frame output
import sys,traceback; from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
import cv2,numpy as np,scail,swapseg as w; from clean2 import load,save,I,O; from gpu_slot import gpu_slot
from scipy.ndimage import median_filter,gaussian_filter1d
CW,CH,K,FY=512,896,2.75,.36; DARK={'F3'}   # shots where the white wall of the photo shows as a rim
def hint(t,W):   # head position from the person mask of the driving clip, keeps the detector off the background
    p=sorted(O.glob(f'maskA_{t}d_0000?.mp4'))
    if not p: return None
    m=load(p[-1])[...,0]>127; k=1280/848; o=[]
    for q in m: y,x=np.where(q); h=y.min(); o.append((np.median(x[y<h+25])*k-(480*k-W)/2,h*k))
    return np.array(o)
def track(a,hd=None):
    c=cv2.CascadeClassifier(cv2.data.haarcascades+'haarcascade_frontalface_alt2.xml'); n=len(a); r=np.full((n,3),np.nan); last=None
    for j,f in enumerate(a):
        d=c.detectMultiScale(cv2.cvtColor(f,6),1.05,4,minSize=(45,45))
        if hd is not None: hx,hy=hd[min(j,len(hd)-1)]; d=[q for q in d if abs(q[0]+q[2]/2-hx)<.7*q[2] and abs(q[1]-hy)<.6*q[2]]
        if len(d):
            q=max(d,key=lambda q:q[2]) if last is None else min(d,key=lambda q:abs(q[0]+q[2]/2-last[0])+abs(q[1]+q[3]/2-last[1])+2*abs(q[2]-last[2]))
            v=(q[0]+q[2]/2,q[1]+q[3]/2,q[2])
            if last is None or abs(v[0]-last[0])+abs(v[1]-last[1])<1.2*last[2]: r[j]=v; last=v
    ok=~np.isnan(r[:,0]); print('faces',ok.sum(),'/',n,'width',np.nanmin(r[:,2]),np.nanmedian(r[:,2]),np.nanmax(r[:,2]))
    for k in range(3): r[:,k]=np.interp(np.arange(n),np.where(ok)[0],r[ok,k]); r[:,k]=gaussian_filter1d(median_filter(r[:,k],9,mode='nearest'),4 if k<2 else 8,mode='nearest')
    return r
def mats(r): return [np.float32([[s,0,CW/2-x*s],[0,s,CH*FY-y*s]]) for x,y,s in ((x,y,CW/(q*K)) for x,y,q in r)]
def prep(t,f):
    a=load(O/f); r=track(a,hint(t,a.shape[2])); np.save(f'sh_{t}.npy',r); save(I/f'sh_{t}.mp4',np.stack([cv2.warpAffine(f,m,(CW,CH),flags=cv2.INTER_LANCZOS4,borderMode=cv2.BORDER_REPLICATE) for f,m in zip(a,mats(r))]))
if __name__=='__main__':
    try:
        J=[x.split('=') for x in sys.argv[1:]]
        for t,f in J: prep(t,f)
        with gpu_slot('comfyui_swap-SCAIL2脸部'):
            w.start()
            for t,f in J:
                g=scail.graph(t,CW,CH,'sh',('yp364_al_dk.png' if t in DARK else 'yp364_al.png',),42,'_h364'); g['31']['inputs']['text']='一位中国男士，黑色短发，圆脸，穿黑色短袖翻领上衣，对着镜头讲话，半身近景，面部细节清晰，皮肤纹理真实，真实摄影，光线自然'; w.run('shead_'+t,g)
            w.free()
        w.log('SHEAD DONE')
    except BaseException: w.log(traceback.format_exc()); w.log('SHEAD DONE failed')
