# drive5.py TAG... : d5 = Wan person (tight cutout) over the TRUE background (own frame's original pixels, else the shot mosaic, last gaps copied from a similar sharp patch)
import sys; _a=sys.argv[1:]; sys.argv=sys.argv[:1]; sys.path.insert(0,'.')
import cv2,numpy as np,warnings; warnings.filterwarnings('ignore'); from clean2 import load,save,I,O; import plate3,pickle; from plate3 import build,kp,local,R
E=lambda k:cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(k,k))
def fill(m,ok):   # exemplar fill, small patches first
    m=m.copy(); ok=ok.copy(); r=10
    k=0
    while True:
        need=~ok; need&=valid
        if not need.any(): return m
        edge=need&(cv2.dilate(ok.astype(np.uint8),np.ones((3,3)))>0); ys,xs=np.where(edge)
        if not len(ys): return m
        cf=cv2.boxFilter(ok.astype(np.float32),-1,(2*r+1,2*r+1)); i=np.argmax(cf[ys,xs]); y,x=ys[i],xs[i]; y=min(max(y,r),m.shape[0]-r-1); x=min(max(x,r),m.shape[1]-r-1)
        t=m[y-r:y+r+1,x-r:x+r+1]; to=ok[y-r:y+r+1,x-r:x+r+1]
        y0,y1,x0,x1=max(y-45,0),min(y+46,m.shape[0]),max(x-190,0),min(x+191,m.shape[1]); S=m[y0:y1,x0:x1]; so=src[y0:y1,x0:x1]
        d=cv2.matchTemplate(S,t,cv2.TM_SQDIFF,mask=np.repeat(to[...,None],3,2).astype(np.uint8)); full=cv2.erode(so.astype(np.uint8),np.ones((2*r+1,2*r+1)),borderValue=0)[r:-r,r:-r]>0; d[~full]=np.inf; d=np.nan_to_num(d,nan=np.inf)
        if not np.isfinite(d).any(): ok[y,x]=True; continue
        a,b=np.unravel_index(np.argmin(d),d.shape); q=S[a:a+2*r+1,b:b+2*r+1]; w=~to; t[w]=q[w]; to[w]=True; k+=1
def paintF2(M,m,src):   # the carton wall behind the body: every box is plain, so continue the box faces and edges (coordinates read off the mosaic, zoom 2.4 from (130,160))
    q=lambda x,y:(int(130+x/2.4),int(160+y/2.4)); c=lambda x,y:np.median(m[q(x,y)[1]-5:q(x,y)[1]+6,q(x,y)[0]-5:q(x,y)[0]+6].reshape(-1,3),0); A=M.astype(np.float32); B=A.copy()
    def box(x0,y0,x1,y1,cl,cr=None):
        a,b=q(x0,y0),q(x1,y1); w=np.linspace(0,1,max(b[0]-a[0],1))[None,:,None]; B[a[1]:b[1],a[0]:b[0]]=cl*(1-w)+(cl if cr is None else cr)*w
    box(165,180,505,412,c(230,330),c(475,300)); box(45,412,505,419,np.array([45,50,60.])); box(158,419,585,735,c(100,640),c(100,640)*.93); box(585,419,688,735,np.array([22,22,28.]),np.array([45,50,75.]))
    cv2.ellipse(B,q(584,470),(int(85/2.4),int(95/2.4)),0,90,270,(62,60,62),-1,cv2.LINE_AA); box(585,419,688,735,np.array([22,22,28.]),np.array([45,50,75.]))
    box(140,735,780,741,np.array([60,70,90.])); box(140,741,360,1060,c(60,900),c(60,900)*.97); box(360,741,785,1060,c(590,900),c(740,1000)); box(357,741,361,1060,np.array([60,70,90.])); box(150,1055,590,1300,np.array([50,60,82.]),np.array([38,44,60.]))
    cv2.circle(B,q(442,376),8,(45,48,55),-1,cv2.LINE_AA)
    a,b=q(632,797),q(690,880); B[a[1]:b[1],a[0]:b[0]]=(215,208,205); a,b=q(385,137),q(460,222); B[a[1]:b[1],q(415,0)[0]:b[0]]=(215,208,205)
    B+=cv2.GaussianBlur(np.random.default_rng(1).normal(0,9,B.shape[:2]).astype(np.float32),(0,0),1.6)[...,None]; B=cv2.GaussianBlur(B,(0,0),.8)
    z=np.zeros(src.shape,np.float32); a,b=q(45,150),q(785,1300); z[a[1]:b[1],a[0]:b[0]]=1; k=cv2.GaussianBlur(z*cv2.dilate((~src).astype(np.uint8),E(3)),(0,0),1.2)[...,None]; return np.clip(A*(1-k)+B*k,0,255).astype(np.uint8)
for t in _a:
    bad,hs,m,c=pickle.load(open(f'mos_{t}.pkl','rb')); raw=load(I/f'raw_{t[:2]}.mp4'); A,Z=plate3.SEGS.get(t,(0,len(raw))); raw=raw[A:Z]; n=len(raw); H,W=m.shape[:2]
    if t=='F2':   # what is still missing: the finished SCAIL picture of F1 (same boxes, same camera)
        sf=load(I/'sF1_480.mp4'); sb=load(sorted(O.glob('maskA_sF1_0000?.mp4'))[-1])[...,0]>127; sb=np.stack([cv2.dilate(sb[max(0,j-1):j+2].any(0).astype(np.uint8),E(15))>0 for j in range(len(sf))]); r=n//2
        _,m1,c1=build('F1',sf[::2],sb[::2],m.copy(),c>0,kp(raw[r],bad[r])); ok=c>0; D=m.astype(np.float32)-m1; both=(ok&(c1>0)).astype(np.float32); B=lambda q:cv2.GaussianBlur(q,(0,0),30); m1=np.clip(m1+B(D*both[...,None])/(B(both)[...,None]+1e-3),0,255)
        k=cv2.GaussianBlur(cv2.erode(ok.astype(np.uint8),E(5)).astype(np.float32),(0,0),1.5)[...,None]; k[~(c1>0)]=1; m=np.where(ok[...,None],m*k+m1*(1-k),m1).astype(np.uint8); c=np.where(ok,c,c1); print('left',(c==0)[80:-80,120:-120].sum())
    z=np.zeros((H,W),np.uint8); cs,_=cv2.findContours((c>0).astype(np.uint8),cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE); cv2.drawContours(z,[cv2.convexHull(np.vstack([q for q in cs if cv2.contourArea(q)>500]))],-1,1,-1); valid=z>0; valid[-70:]=False
    src=c>0; M=fill(m,src&valid); gp=(~src)&valid&(t[:2] not in ('G3','G9')); sm=cv2.medianBlur(cv2.medianBlur(cv2.inpaint(m,(~src).astype(np.uint8)*255,5,cv2.INPAINT_TELEA) if t=='F2' else M,15),15); gk=cv2.GaussianBlur(gp.astype(np.float32),(0,0),1.5)[...,None]; M=(M*(1-gk)+sm*gk).astype(np.uint8); M=paintF2(M,m,src) if t=='F2' else M; cv2.imwrite(f'mosf_{t}.png',M)
    d=load(I/f'd2_{t[:2]}.mp4')[A:Z]; nm=load(sorted(O.glob(f'maskA_{t[:2]}d_0000?.mp4'))[-1])[A:Z,...,0]>127; out=[]; pl=[]
    for j in range(n):
        b=cv2.warpPerspective(M,np.linalg.inv(hs[j]),(480,848),flags=cv2.INTER_CUBIC,borderMode=cv2.BORDER_REPLICATE); g=~bad[j]; b=R(b,local(raw[j],b,g)).astype(np.float32)
        D=raw[j].astype(np.float32)-b; wt=g.astype(np.float32); G=lambda q:cv2.GaussianBlur(q,(0,0),30); b+=G(np.clip(D,-30,30)*wt[...,None])/(G(wt)[...,None]+1e-3)
        k=cv2.GaussianBlur(cv2.erode(g.astype(np.uint8),E(5)).astype(np.float32),(0,0),1.5)[...,None]; b=np.clip(raw[j]*k+b*(1-k),0,255); pl.append(b.astype(np.uint8))
        a=cv2.GaussianBlur(cv2.erode(nm[j].astype(np.uint8),E(5)).astype(np.float32),(0,0),1.)[...,None]; out.append((d[j]*a+b*(1-a)).astype(np.uint8))
    inv=(M.max(2)==0).astype(np.uint8)
    for j in range(n):
        e=cv2.warpPerspective(inv,np.linalg.inv(hs[j]),(480,848),borderValue=1)*bad[j]; e=cv2.GaussianBlur(cv2.dilate(e,E(9)).astype(np.float32),(0,0),3)[...,None]; out[j]=(out[j]*(1-e)+d[j]*e).astype(np.uint8)
    while (len(out)-1)%4: out.append(out[-1]); pl.append(pl[-1])
    save(I/f'd5_{t}.mp4',np.stack(out),5); save(I/f'pl_{t}.mp4',np.stack(pl),5); print(t,flush=True)
    q=[int(x*(n-1)) for x in (.07,.35,.75)]; cv2.imwrite(f'd5_{t}.png',np.vstack([np.hstack([cv2.resize(v[j][200:700],None,fx=1.35,fy=1.35,interpolation=cv2.INTER_CUBIC) for j in q]) for v in (pl,out)]))
