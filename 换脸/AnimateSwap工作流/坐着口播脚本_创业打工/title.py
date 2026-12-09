import sys; sys.path.insert(0,'.'); A=sys.argv; sys.argv=A[:1]
import cv2,numpy as np
from clean2 import load,save,I,O
raw=load(I/'raw_G1.mp4'); p=load(I/'p2_G1.mp4')[:len(raw)]; n=len(raw)
pm=(load(O/'mask_G1_00001.mp4')[...,0]>127)[:n]; P=np.stack([cv2.dilate(m.astype(np.uint8),np.ones((25,25)))>0 for m in pm])
# static title: strokes yellow in most frames
hs=np.stack([cv2.cvtColor(f,cv2.COLOR_BGR2HSV) for f in raw]); y=((hs[...,0]>=18)&(hs[...,0]<=40)&(hs[...,1]>60)&(hs[...,2]>150)).mean(0)>.8; y[:80]=0; y[200:]=0
T=cv2.dilate(y.astype(np.uint8),cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(15,15)))>0; print('title px',T.sum())
band=np.zeros((848,480),bool); band[:330]=True
s=cv2.SIFT_create(4000,contrastThreshold=.02); kd=[s.detectAndCompute(cv2.cvtColor(f,cv2.COLOR_BGR2GRAY),(band&~T&~P[j]).astype(np.uint8)*255) for j,f in enumerate(raw)]
bf=cv2.BFMatcher(); out=p.copy(); gaps=[]; step=[np.eye(3)]
def hom(q,j):
    mt=[a for a,b in bf.knnMatch(kd[q][1],kd[j][1],k=2) if a.distance<.75*b.distance]
    M,ok=cv2.findHomography(np.float32([kd[q][0][a.queryIdx].pt for a in mt]),np.float32([kd[j][0][a.trainIdx].pt for a in mt]),cv2.RANSAC,1.5); return M,int(ok.sum())
inl=[]
for j in range(1,n): M,k=hom(j-1,j); step.append(M); inl.append(k)
print('min inliers',min(inl)); C=[np.eye(3)]
for j in range(1,n): C.append(step[j]@C[-1])      # frame 0 -> frame j
for j in range(n):
    need=T.copy(); f=raw[j].astype(np.float32).copy()
    for q in sorted(range(n),key=lambda q:abs(abs(q-j)-7)):
        if q==j or need.sum()<20: continue
        M=C[j]@np.linalg.inv(C[q])
        W=cv2.warpPerspective(raw[q],M,(480,848),flags=cv2.INTER_CUBIC).astype(np.float32); g=cv2.warpPerspective((~(T|P[q])).astype(np.uint8)*255,M,(480,848))>250
        ring=(cv2.dilate(T.astype(np.uint8),np.ones((15,15)))>0)&~T&g
        if ring.sum()<300: continue
        d=raw[j][ring]-W[ring]
        if np.abs(d-d.mean(0)).mean()>18: continue
        u=need&g; f[u]=W[u]+d.mean(0); need&=~g
    gaps.append(int(need.sum())); f=np.clip(f,0,255).astype(np.uint8)
    if need.any(): f=cv2.inpaint(f,need.astype(np.uint8)*255,4,cv2.INPAINT_TELEA)
    # replace the whole title zone (swap output smeared it), feathered
    z=np.zeros((848,480),np.float32); z[70:208,40:440]=1; z=cv2.GaussianBlur(z,(0,0),5)[...,None]; z[P[j]]=0
    dm=(p[j][215:235,40:440].astype(float)-raw[j][215:235,40:440]).mean((0,1)); dm=np.clip(dm,-6,6)
    out[j]=np.clip(p[j]*(1-z)+(f+dm)*z,0,255)
print('gaps',gaps); save(I/'p3_G1.mp4',out)
