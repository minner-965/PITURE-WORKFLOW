# plate3.py : shot mosaic from original pixels with local (flow) alignment; F2 borrows the same scene from F1
import sys; sys.path.insert(0,'.')
import cv2,numpy as np,seg,glob,warnings; warnings.filterwarnings('ignore'); from clean2 import load,save,I,O,rects,text
E=lambda k:cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(k,k)); X,Y=120,80; W,H=480+2*X,848+2*Y; GR=lambda f:cv2.cvtColor(f,cv2.COLOR_BGR2GRAY)
def masks(t):
    raw=load(I/f'raw_{t}.mp4'); n=len(raw); p=t[0]; u='G1' if t=='G9' else t; sc=(seg.F if p=='F' else seg.G)[int(u[1])-1]; rs=rects(u,sc); cor=(raw.min(3).min(0)>105) if p=='F' else None
    T=np.stack([text(u,f,rs,cor) for f in raw])>0; T=np.stack([T[max(0,j-3):j+4].any(0) for j in range(n)])
    for j in range(n):
        for (a,b,c,d) in rs: T[j][b:d,a:c]=cv2.morphologyEx(cv2.dilate(T[j][b:d,a:c].astype(np.uint8),np.ones((9,9))),cv2.MORPH_CLOSE,np.ones((9,31)))>0
    if t=='G2': T[14:24,270:760]=True
    if u=='G1':
        T[:,200:]=False; T[11:18,565:690,80:462]=True; T[18:,588:690,80:462]=True
    if t=='F3': T[:10,330:560]=True
    pm=(load(O/f'mask_{t}_00001.mp4')[...,0]>127)[:n]
    for k in (sorted(O.glob(f'maskA_{t}c_0000?.mp4'))[-1:] or [O/f'maskraw_{t}_00001.mp4']): pm=pm|(load(k)[...,0]>127)[:n]
    pm=np.stack([cv2.dilate(pm[max(0,j-1):j+2].any(0).astype(np.uint8),E(17))>0 for j in range(n)]); return raw,T|pm
sift=cv2.SIFT_create(4000); bf=cv2.BFMatcher(); kp=lambda f,b:sift.detectAndCompute(GR(f),(~b).astype(np.uint8)*255)
def hom(a,b):
    m=[p for p,q in bf.knnMatch(a[1],b[1],k=2) if p.distance<.75*q.distance]
    if len(m)<20: return None
    M,ok=cv2.findHomography(np.float32([a[0][p.queryIdx].pt for p in m]),np.float32([b[0][p.trainIdx].pt for p in m]),cv2.RANSAC,2.5); return M if M is not None and ok.sum()>=16 else None
dis=cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM); dis.setFinestScale(1)
def local(dst,src,ok,s=14):   # move src onto dst: flow measured where both are real, spread smoothly over the rest
    F=dis.calc(GR(dst),GR(src),None); good=ok&(np.linalg.norm(F,axis=2)<14); w=cv2.erode(good.astype(np.uint8),E(13)).astype(np.float32)+1e-6*good; num=den=0
    for k,q in ((s,1.),(s*3,.02),(s*9,.0004)): num=num+q*cv2.GaussianBlur(F*w[...,None],(0,0),k); den=den+q*cv2.GaussianBlur(w,(0,0),k)
    F=num/(den[...,None]+1e-9); g=np.mgrid[0:src.shape[0],0:src.shape[1]].astype(np.float32); return (g[1]+F[...,0]).astype(np.float32),(g[0]+F[...,1]).astype(np.float32)
R=lambda f,m,i=cv2.INTER_CUBIC:cv2.remap(f,m[0],m[1],i,borderMode=cv2.BORDER_REPLICATE)
def build(t,frames,bads,base=None,bok=None,ref=None):
    S=np.float64([[1,0,X],[0,1,Y],[0,0,1]]); r=len(frames)//2; k0=ref or kp(frames[r],bads[r]); hs=[]; ws=[]; gs=[]
    for q in range(len(frames)):
        M=hom(kp(frames[q],bads[q]),k0); hs.append(None if M is None else S@M)
        if M is None: continue
        w=cv2.warpPerspective(frames[q],S@M,(W,H),flags=cv2.INTER_CUBIC); g=cv2.warpPerspective((~bads[q]).astype(np.uint8)*255,S@M,(W,H))>250
        if base is None: base,bok=w.copy(),g.copy()
        elif q%1==0:
            m=local(base,w,g&bok); w=R(w,m); g=R(g.astype(np.uint8)*255,m,cv2.INTER_LINEAR)>250; n=g&~bok; base[n]=w[n]; bok=bok|g
        ws.append(w); gs.append(g)
    ws=np.stack(ws).astype(np.float32); gs=np.stack(gs); cnt=gs.sum(0); out=np.zeros((H,W,3),np.uint8)
    for y in range(0,H,64):
        a=ws[:,y:y+64].copy(); a[~gs[:,y:y+64]]=np.nan; out[y:y+64]=np.nan_to_num(np.nanmedian(a,0)).astype(np.uint8)
    return hs,out,cnt
SEGS={'G9a':(0,15),'G9b':(11,77)}
def full(t):
    raw,bad=masks(t[:2])
    if t in SEGS: a,b=SEGS[t]; raw,bad=raw[a:b],bad[a:b]
    hs,m,c=build(t,raw,bad)
    if t=='F2':
        r1,b1=masks('F1'); r=len(raw)//2; _,m1,c1=build('F1',r1[::2],b1[::2],m.copy(),c>0,kp(raw[r],bad[r])); ok=(c>1); nw=(c1>0)&~ok
        D=m.astype(np.float32)-m1; both=(ok&(c1>0)).astype(np.float32); B=lambda q:cv2.GaussianBlur(q,(0,0),30); m1=np.clip(m1+B(D*both[...,None])/(B(both)[...,None]+1e-3),0,255)
        k=cv2.GaussianBlur(cv2.erode(ok.astype(np.uint8),E(5)).astype(np.float32),(0,0),1.5)[...,None]; k[~(c1>0)]=1; m=np.where(ok[...,None],m*k+m1*(1-k),m1).astype(np.uint8); c=np.where(ok,c,c1)
    return raw,bad,hs,m,c
if __name__=='__main__':
    for t in sys.argv[1:]:
        raw,bad,hs,m,c=full(t); s=m.copy(); s[c==0]=(255,0,255); cv2.imwrite(f'mos_{t}.png',s); print(t,(c==0)[80:-80,120:-120].sum(),flush=True)
        import pickle; pickle.dump((bad,hs,m,c),open(f'mos_{t}.pkl','wb'))
