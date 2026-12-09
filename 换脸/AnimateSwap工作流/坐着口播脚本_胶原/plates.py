# plates.py : per seated take, a clean background plate in the coordinates of the take's middle frame (the source title and captions are fixed on screen while the camera moves,
# so what they hide shows up in other frames); median of aligned frames without person/title/caption, LaMa (titleclean.lama) only where never seen.
# writes s1/H_{t}.npy (mid frame -> every source frame of the take), s1/plate_{t}.npy + pcount_{t}.npy (raw, for ipbg), s1/plate_{t}_full.png (completed, for prep)
import cv2,numpy as np,sys; sys.path.insert(0,'.'); from clean2 import load
TAKES=[('A',30,260),('B',300,650),('C',700,1270)]; TB=[]; CAP=(850,1065)   # 胶原: one locked-off take, title already replaced in s1/src.mp4 (mksrc.py)
def lama(img,hole):
    import torch
    L=torch.jit.load('D:/AnimateSwap/models_extra/lama/big-lama.pt',map_location='cpu').eval(); h,w_=img.shape[:2]; H8,W8=(h+7)//8*8,(w_+7)//8*8
    x=np.pad(cv2.cvtColor(img,cv2.COLOR_BGR2RGB),((0,H8-h),(0,W8-w_),(0,0)),mode='edge'); m=np.pad(hole,((0,H8-h),(0,W8-w_)),mode='edge')
    with torch.no_grad(): y=L(torch.from_numpy(x).permute(2,0,1)[None].float()/255,torch.from_numpy((m>0).astype(np.float32))[None,None])
    return cv2.cvtColor((y[0].permute(1,2,0).numpy()*255).clip(0,255).astype(np.uint8)[:h,:w_],cv2.COLOR_RGB2BGR)
fr=load('s1/src.mp4'); m10=load('D:/AnimateSwap/ComfyUI/ComfyUI/output/AnimateSwap/胶原原片人_00001.mp4')[...,0]>127
E61=cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(61,61))
def person(j): return cv2.dilate(cv2.resize(m10[min(j//3,len(m10)-1)].astype(np.uint8),(720,1280),interpolation=cv2.INTER_NEAREST),E61)>0
def overlay():
    o=np.zeros((1280,720),bool)
    for x0,y0,x1,y1 in TB: o[y0-6:y1+6,x0-6:x1+6]=True
    o[CAP[0]:CAP[1]]=True; return o
OV=overlay(); sift=cv2.SIFT_create(2000)
for t,x,y in TAKES:
    r=(x+y)//2; ref=fr[r]; mk=(~(person(r)|OV)).astype(np.uint8)*255; k1,d1=sift.detectAndCompute(cv2.cvtColor(ref,6),mk); H=[]; inl=[]
    for j in range(x,y):
        k2,d2=sift.detectAndCompute(cv2.cvtColor(fr[j],6),(~(person(j)|OV)).astype(np.uint8)*255)
        g=[p for p,q in cv2.BFMatcher().knnMatch(d1,d2,k=2) if p.distance<.75*q.distance]
        A,ok=cv2.estimateAffine2D(np.float32([k1[p.queryIdx].pt for p in g]),np.float32([k2[p.trainIdx].pt for p in g]),ransacReprojThreshold=2)
        H.append(A if A is not None else (H[-1] if H else np.float64([[1,0,0],[0,1,0]]))); inl.append(int(ok.sum()) if ok is not None else 0)
    H=np.stack(H); np.save(f's1/H_{t}.npy',H); print(t,'frames',len(H),'inliers min/median',min(inl),int(np.median(inl)),flush=True)
    F=[];V=[]
    for j in range(x,y,2):
        Hi=cv2.invertAffineTransform(H[j-x].astype(np.float32)); ok=~(person(j)|OV)
        F.append(cv2.warpAffine(fr[j],Hi,(720,1280),flags=cv2.INTER_LINEAR)); V.append(cv2.warpAffine(ok.astype(np.uint8),Hi,(720,1280),flags=cv2.INTER_NEAREST,borderValue=0)>0)
    F=np.stack(F); V=np.stack(V); plate=np.zeros((1280,720,3),np.uint8); cnt=V.sum(0)
    for a in range(0,1280,64):
        f=F[:,a:a+64].astype(np.float32); f[~V[:,a:a+64]]=np.nan
        with np.errstate(all='ignore'): plate[a:a+64]=np.nan_to_num(np.nanmedian(f,0)).astype(np.uint8)
    np.save(f's1/plate_{t}.npy',plate); np.save(f's1/pcount_{t}.npy',cnt)
    hole=cv2.dilate((cnt<3).astype(np.uint8),np.ones((5,5))); full=lama(np.where(hole[...,None]>0,ref,plate),hole)
    cv2.imwrite(f's1/plate_{t}_full.png',full); print(t,'never seen in title area',round(float((cnt[850:1065]<3).mean()),3),flush=True)
    cv2.imwrite(f's1/plate_{t}_cmp.jpg',np.vstack([ref[80:300],full[80:300]]))
