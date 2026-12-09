# fhead.py prep|run|paste TAG ... : LAST pass - SCAIL-2 repaints the whole head from the already lip-synced 25 fps picture, so the face is drawn in one piece
import sys,traceback; from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
import cv2,numpy as np,scail,shead,sstitch,swapseg as w,lip4; from clean2 import load,save,I,O; from gpu_slot import gpu_slot
CW,CH=shead.CW,shead.CH; LIGHT=set(); INNER={'G1','G2','G3','G4','F1','F2'}   # INNER: outline stays the full picture's, only the inside of the head is new
TIGHT=set()   # TIGHT: light wall, cut close to the hair;  LIGHT:
E=lambda k:cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(k,k))
def prep(t):
    b=load(f'l4o_{t}_low.mp4'); R=np.load(f'l4_{t}.npy'); c=[cv2.warpAffine(f,m,(CW,CH),flags=cv2.INTER_AREA if m[0,0]<1 else cv2.INTER_LANCZOS4,borderMode=cv2.BORDER_REPLICATE) for f,m in zip(b,shead.mats(R))]
    while (len(c)-1)%4: c.append(c[-1])
    save(I/f'fh_{t}.mp4',np.stack(c),6); print(t,len(b),len(c),flush=True)
def register(h,drv,A,B,n,cy):
    """the repainted head comes out a few pixels smaller or shifted: line it up with the picture it is pasted on (affine per frame, smoothed over time)"""
    from scipy.ndimage import gaussian_filter1d,median_filter
    y=np.arange(CH)[:,None]; T=np.full((n,6),np.nan); g=lambda f,m:cv2.GaussianBlur(np.where(m,cv2.cvtColor(f,6),128).astype(np.uint8),(0,0),2)
    for j in range(n):
        z=((cv2.dilate(A[j].astype(np.uint8),E(15))>0)&(y<cy+150)&(y>cy-230)).astype(np.uint8)*255; W=np.float32([[1,0,0],[0,1,0]])
        try:
            c,W=cv2.findTransformECC(g(drv[j],A[j]),g(h[j],B[j]),W,cv2.MOTION_AFFINE,(3,80,1e-5),z,5)
            if c>.8 and abs(W[0,0]-1)<.12 and abs(W[1,1]-1)<.12 and np.abs(W@[CW/2,cy,1]-[CW/2,cy]).max()<25: T[j]=W.ravel()
        except cv2.error: pass
    ok=np.where(~np.isnan(T[:,0]))[0]; print('  registered',len(ok),'/',n,'scale',np.nanmedian(T[:,0]).round(3),np.nanmedian(T[:,4]).round(3))
    for k in range(6): T[:,k]=gaussian_filter1d(median_filter(np.interp(np.arange(n),ok,T[ok,k]),5,mode='nearest'),1.2)
    w=lambda f,W,i:cv2.warpAffine(f,np.float32(W).reshape(2,3),(CW,CH),flags=i|cv2.WARP_INVERSE_MAP,borderMode=cv2.BORDER_REPLICATE)
    return [w(h[j],T[j],cv2.INTER_LANCZOS4) for j in range(n)],[w(B[j].astype(np.uint8),T[j],cv2.INTER_NEAREST)>0 for j in range(n)]
def paste(t):
    b=load(f'l4b_{t}.mp4'); R=np.load(f'l4_{t}.npy'); h=load(sorted(O.glob(f'SCAIL_{t}_fh_512_0000?.mp4'))[-1]); M=shead.mats(R); n=len(b); cy=int(CH*shead.FY); drv=load(I/f'fh_{t}.mp4')
    # only the person's own head is taken from the last pass; the wall round it stays the full picture's (no doubled lettering)
    A,B=[load(sorted(O.glob(f'maskA_{k}{t}_0000?.mp4'))[-1])[...,0]>127 for k in ('hd','ho')]; y,x=np.mgrid[0:CH,0:CW].astype(np.float32); m=[]
    for j in range(n):      # a frame where SAM lost the person borrows the other mask
        if A[j].mean()<.1: A[j]=B[j]
        elif B[j].mean()<.1: B[j]=A[j]
    assert min(q.mean() for q in A[:n])>.1
    h,B=register(h,drv,A,B,n,cy)
    Wd=np.interp(y-cy,[10,120],[CW/2+60,112]).astype(np.float32); neck=np.clip((cy+178-y)/40,0,1)*np.clip((Wd-np.abs(x-CW/2))/30,0,1)   # narrows smoothly to the collar: no step across a shoulder or a raised arm
    for j in range(n):
        if t in INNER: m.append(cv2.GaussianBlur(cv2.erode((A[j]&B[j]).astype(np.uint8),E(11)).astype(np.float32),(0,0),2.5)*neck); continue
        u=cv2.dilate((A[j]|B[j]).astype(np.uint8),E(5 if t in TIGHT else 13)); m.append(cv2.GaussianBlur(u.astype(np.float32),(0,0),1.5 if t in TIGHT else 3.5)*neck)
    S=lambda j:cv2.erode((A[j]&B[j]).astype(np.uint8),E(9)).astype(bool)&(np.abs(y-cy)<90)
    d=np.mean([cv2.cvtColor(drv[j],cv2.COLOR_BGR2LAB).astype(np.float32)[S(j)].mean(0)-cv2.cvtColor(h[j],cv2.COLOR_BGR2LAB).astype(np.float32)[S(j)].mean(0) for j in range(0,n,3)],0); print(t,'colour',d.round(1)); out=[]
    for j in range(n):
        q=cv2.cvtColor(np.clip(cv2.cvtColor(h[j],cv2.COLOR_BGR2LAB)+d,0,255).astype(np.uint8),cv2.COLOR_LAB2BGR); V=np.linalg.inv(np.vstack([M[j],[0,0,1]]))[:2]; sz=(b.shape[2],b.shape[1])
        W=cv2.warpAffine(q,V,sz,flags=cv2.INTER_LANCZOS4); a=cv2.warpAffine(m[j],V,sz)[...,None]; out.append(np.clip(b[j]*(1-a)+W*a,0,255).astype(np.uint8))
    lip4.wr(f'l4o_{t}_fin.mp4',out,crf=8)
if __name__=='__main__':
    c,*T=sys.argv[1:]
    if c=='prep': [prep(t) for t in T]
    elif c=='paste': [paste(t) for t in T]
    else:
        try:
            with gpu_slot('comfyui_swap-整头重画'):
                w.start()
                for t in T:
                    g=scail.graph(t,CW,CH,'fh',('yp364_al.png' if t in LIGHT else 'yp364_al_dk.png',),42,''); g['31']['inputs']['text']='一位中国男士，黑色短发，圆脸，穿黑色短袖翻领上衣，对着镜头讲话，口型清晰，半身近景，面部细节清晰，皮肤纹理真实，真实摄影，光线自然'; w.run('fhead_'+t,g)
                w.free()
            w.log('FHEAD DONE')
        except BaseException: w.log(traceback.format_exc()); w.log('FHEAD DONE failed')
