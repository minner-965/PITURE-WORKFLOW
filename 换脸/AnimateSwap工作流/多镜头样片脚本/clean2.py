# fill caption strokes outside the person from neighbouring frames (homography), rest by Telea; smooth the person mask in time
import cv2,numpy as np,subprocess,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent)); import seg
from swapseg import FF,I
from clean import CROP
O=Path('D:/AnimateSwap/ComfyUI/ComfyUI/output/AnimateSwap')
def load(p):
    c=cv2.VideoCapture(str(p)); r=[]
    while True:
        ok,f=c.read()
        if not ok: return np.stack(r)
        r.append(f)
def save(p,a,crf=8):
    h,w=a.shape[1:3]; subprocess.run([FF,'-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s',f'{w}x{h}','-r','16','-i','-','-f','lavfi','-i','anullsrc=r=44100:cl=mono','-t',str(len(a)/16),'-c:v','libx264','-crf',str(crf),'-pix_fmt','yuv420p','-c:a','aac',str(p)],input=np.ascontiguousarray(a).tobytes(),check=True)
def rects(tag,sc):
    p=tag[0]; out=[]
    for x,y,w,h in sc[4]:
        if p=='F':
            if y==0: continue
            X,Y,W,H=CROP[tag]; k=480/W; x,y,w,h=[q*1.5 for q in (x,y,w,h)]; x,y,w,h=(x-X)*k,(y-Y)*k,w*k,h*k
        out.append((max(int(x)-14,0),max(int(y)-14,0),min(int(x+w)+14,480),min(int(y+h)+14,848)))
    return out
def text(tag,f,rs,corner):
    h=cv2.cvtColor(f,cv2.COLOR_BGR2HSV).astype(int); H,s,v=h[...,0],h[...,1],h[...,2]; g=cv2.cvtColor(f,cv2.COLOR_BGR2GRAY)
    col=(H>=18)&(H<=38)&(s>70)&(v>150)
    wh=(v>205)&(s<50)
    if tag[0]=='F': col|=((H>=140)&(H<=178)&(s>80)&(v>100))|((H>=38)&(H<=85)&(s>110)&(v>110)); 
    m=np.zeros(g.shape,np.uint8)
    for i,(a,b,c,d) in enumerate(rs):
        title=tag=='G1' and i==0; cor=tag[0]=='F' and b>780
        q=(col if title else col|wh)
        if tag in('G1','G2') and not title: q=q|(cv2.absdiff(g,cv2.medianBlur(g,41))>28)
        t=corner if cor and corner is not None else q
        m[b:d,a:c]=np.maximum(m[b:d,a:c],t[b:d,a:c].astype(np.uint8)*255)
    return cv2.dilate(m,cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(15,15) if tag[0]=='G' else (13,13)))
WIDE={'G1':(range(40,47),(0,505,480,670))}; POP={'G2':range(16,22)}; HOLD={'F':10,'G':7}   # POP: frames where the caption zooms over the whole picture
if __name__=='__main__':
    ONLY=sys.argv[1:]
    for p,L in (('F',seg.F),('G',seg.G)):
        for i,sc in enumerate(L,1):
            tag=f'{p}{i}'
            if ONLY and tag not in ONLY: continue
            raw=load(I/f'raw_{tag}.mp4'); n=len(raw); cl=(load(O/f'mask_{tag}_00001.mp4')[...,0]>127)[:n]; rw=(load(O/f'maskraw_{tag}_00001.mp4')[...,0]>127)[:n]
            rs=rects(tag,sc); corner=(raw.min(3).min(0)>105) if p=='F' else None
            T=np.stack([text(tag,f,rs+[WIDE[tag][1]] if tag in WIDE and j in WIDE[tag][0] else rs,corner) for j,f in enumerate(raw)])>0
            if tag=='G4':   # captions never move here: take the strokes that stay bright through the whole shot
                w=(raw[8:].min(3).min(0)>222); w[:490]=0; w[560:]=0; w[:,270:]=0
                hs=np.stack([cv2.cvtColor(f,cv2.COLOR_BGR2HSV) for f in raw[32:]]); y=((hs[...,0]>=18)&(hs[...,0]<=38)&(hs[...,1]>70)&(hs[...,2]>190)).mean(0)>.85; y[:555]=0; y[625:]=0
                E=lambda q:cv2.dilate(q.astype(np.uint8),cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(17,17)))>0
                w,y=E(w),E(y); T=np.stack([(w if j>=1 else w&False)|(y if j>=22 else y&False) for j in range(n)]); print('G4 text px',w.sum(),y.sum())
            T=np.stack([T[max(0,j-3):j+4].any(0) for j in range(n)])   # fading captions: borrow the strokes of neighbouring frames
            for j in POP.get(tag,()): T[j,270:760]=True
            pm=(cl|rw)&~T if tag=='F3' else cl|(rw&~T)   # the tracker sometimes takes a caption bar for an arm
            # bridge gaps the captions cut into the person, drop specks
            pm=np.stack([cv2.morphologyEx(cv2.morphologyEx(m.astype(np.uint8),cv2.MORPH_CLOSE,np.ones((15,15))),cv2.MORPH_CLOSE,np.ones((111,5))) for m in pm])>0
            for j in range(n):
                q,lb,st,_=cv2.connectedComponentsWithStats(pm[j].astype(np.uint8))
                for c in range(1,q):
                    if st[c,4]<350: pm[j][lb==c]=False
            P=np.stack([cv2.dilate(m.astype(np.uint8),np.ones((21,21)))>0 for m in pm])
            sift=cv2.SIFT_create(2500); kd=[sift.detectAndCompute(cv2.cvtColor(f,cv2.COLOR_BGR2GRAY),((~(T[j]|P[j])).astype(np.uint8))*255) for j,f in enumerate(raw)]
            bf=cv2.BFMatcher(); out=[]; left=[]
            for j in range(n):
                f=raw[j].copy(); need=T[j]&~P[j]; tot=need.sum()
                for d in (3,-3,6,-6,10,-10,15,-15,22,-22,30,-30,40,-40):
                    q=j+d
                    if not 0<=q<n or need.sum()<30: continue
                    if kd[q][1] is None or kd[j][1] is None: continue
                    mt=[a for a,b in bf.knnMatch(kd[q][1],kd[j][1],k=2) if a.distance<.75*b.distance]
                    ys,xs=np.where(need); cy=ys.mean()   # favour features near the hole (a plane per region)
                    near=[a for a in mt if abs(kd[j][0][a.trainIdx].pt[1]-cy)<(400 if tag=='G4' else 190)]
                    if len(near)<20: continue
                    M,ok=cv2.findHomography(np.float32([kd[q][0][a.queryIdx].pt for a in near]),np.float32([kd[j][0][a.trainIdx].pt for a in near]),cv2.RANSAC,2)
                    if M is None or ok.sum()<16: continue
                    w=cv2.warpPerspective(raw[q],M,(480,848),flags=cv2.INTER_CUBIC); good=cv2.warpPerspective(((~(T[q]|P[q])).astype(np.uint8))*255,M,(480,848))>250
                    # reject a bad warp: compare on a ring of clean pixels around the hole
                    ring=(cv2.dilate(need.astype(np.uint8),np.ones((25,25)))>0)&~T[j]&~P[j]&good
                    if ring.sum()<100: continue
                    df=raw[j][ring].astype(float)-w[ring]; 
                    if np.abs(df-df.mean(0)).mean()>(16 if tag=='G4' else 11): continue
                    u=need&good; f[u]=np.clip(w[u]+df.mean(0),0,255); need&=~good
                left.append(need.sum()/max(tot,1)); rest=(need|(T[j]&P[j])).astype(np.uint8)*255
                out.append(cv2.inpaint(f,rest,4,cv2.INPAINT_TELEA))
            out=np.stack(out)
            if tag=='F3':   # near-static camera: calm the filled pixels with a short temporal median
                o2=out.copy()
                for j in range(38):
                    u=T[j]&~P[j]; o2[j][u]=np.median(out[max(0,j-5):j+6],axis=0)[u]
                out=o2
            save(I/f'c2_{tag}.mp4',out)
            # person mask: grow 10, hold over +-4 frames
            g=np.stack([cv2.dilate(m.astype(np.uint8),cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(21,21))) for m in pm]); mm=np.stack([g[max(0,j-HOLD[p]):j+HOLD[p]+1].max(0) for j in range(n)])*255
            save(I/f'm2_{tag}.mp4',np.repeat(mm[...,None],3,3),4); print(tag,n,'telea share',round(float(np.mean(left)),2),flush=True)
