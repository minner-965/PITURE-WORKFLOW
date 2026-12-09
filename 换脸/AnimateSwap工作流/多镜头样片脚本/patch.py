# repaint leftover black blocks around the new person from neighbouring clean background
import sys; sys.path.insert(0,'.')
import cv2,numpy as np
from clean2 import load,save,I,O
def plate(bg,hole):
    n=len(bg); s=cv2.SIFT_create(2500); kd=[s.detectAndCompute(cv2.cvtColor(bg[j],cv2.COLOR_BGR2GRAY),(~hole[j]).astype(np.uint8)*255) for j in range(n)]; bf=cv2.BFMatcher(); P=bg.copy(); H=hole.copy()
    for j in range(n):
        for d in (4,-4,8,-8,12,-12,17,-17,24,-24,32,-32,42,-42,55,-55):
            q=j+d
            if not 0<=q<n or H[j].sum()<50: continue
            mt=[a for a,b in bf.knnMatch(kd[q][1],kd[j][1],k=2) if a.distance<.75*b.distance]
            if len(mt)<20: continue
            M,ok=cv2.findHomography(np.float32([kd[q][0][a.queryIdx].pt for a in mt]),np.float32([kd[j][0][a.trainIdx].pt for a in mt]),cv2.RANSAC,3)
            if M is None or ok.sum()<16: continue
            W=cv2.warpPerspective(bg[q],M,(480,848),flags=cv2.INTER_CUBIC); g=cv2.warpPerspective((~hole[q]).astype(np.uint8)*255,M,(480,848))>250
            u=H[j]&g; P[j][u]=W[u]; H[j]&=~g
        if H[j].any(): P[j]=cv2.inpaint(P[j],H[j].astype(np.uint8)*255,4,cv2.INPAINT_TELEA)
    return P,H
for t in sys.argv[1:]:
    out=load(I/f'o2_{t}.mp4'); bg=load(I/f'c2_{t}.mp4')[:len(out)]; mo=(load(O/f'maskout_{t}_00001.mp4')[...,0]>127)[:len(out)]
    pm=((load(O/f'mask_{t}_00001.mp4')[...,0]>127)|(load(O/f'maskraw_{t}_00001.mp4')[...,0]>127))[:len(out)]; hole=np.stack([cv2.dilate(m.astype(np.uint8),np.ones((25,25)))>0 for m in pm])
    P,left=plate(bg,hole); zone=load(I/f'm2_{t}.mp4')[...,0]>127; res=out.copy(); tot=[]
    for j in range(len(out)):
        person=cv2.dilate(mo[j].astype(np.uint8),np.ones((5,5)))>0
        go,gp=[cv2.GaussianBlur(cv2.cvtColor(x,cv2.COLOR_BGR2GRAY).astype(np.float32),(0,0),2) for x in (out[j],P[j])]
        near=cv2.dilate(zone[j].astype(np.uint8),np.ones((65,65)))>0
        bad=near&~person&(go<gp-22)&(go<75)                         # black fill the model left unpainted
        bad=cv2.morphologyEx(bad.astype(np.uint8),cv2.MORPH_OPEN,np.ones((5,5)))
        q,lb,st,_=cv2.connectedComponentsWithStats(bad)
        for c in range(1,q):
            if st[c,4]<90: bad[lb==c]=0
        tot.append(int(bad.sum()))
        if bad.any():
            a=cv2.dilate(bad,np.ones((21,21)))*(~person); a=cv2.GaussianBlur(a.astype(np.float32),(0,0),3)*(~cv2.erode(person.astype(np.uint8),np.ones((3,3))).astype(bool)); a=a[...,None]
            res[j]=np.clip(out[j]*(1-a)+P[j]*a,0,255)
    save(I/f'p2_{t}.mp4',res); print(t,'patched px per frame',tot,'plate gaps',left.sum((1,2)).max())
