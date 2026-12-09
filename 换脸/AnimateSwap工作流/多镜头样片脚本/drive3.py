import sys,glob; _a=sys.argv[1:]; sys.argv=sys.argv[:1]; sys.path.insert(0,'.')
import cv2,numpy as np; from clean2 import load,save,I,O; from patch import plate
R=[]
for t in _a:
    d=load(I/f'd2_{t}.mp4'); c=load(I/f'c2_{t}.mp4'); n=len(c); pm=((load(O/f'mask_{t}_00001.mp4')[...,0]>127)|(load(O/f'maskraw_{t}_00001.mp4')[...,0]>127))[:n]; nm=load(sorted(O.glob(f'maskA_{t}d_0000?.mp4'))[-1])[...,0]>127
    pm=pm|(load(sorted(O.glob(f"maskA_{t}c_0000?.mp4"))[-1])[...,0]>127)[:n]
    r=1 if t=="G2" else 1; pm=np.stack([pm[max(0,j-r):j+r+1].any(0) for j in range(n)])
    hole=np.stack([cv2.dilate(m.astype(np.uint8),np.ones((17,17)))>0 for m in pm]); B,left=plate(c,hole); out=[]
    for j in range(n):
        lf=cv2.GaussianBlur(left[j].astype(np.float32),(0,0),5)[...,None]; b=B[j].astype(np.float32)
        k=cv2.GaussianBlur(cv2.erode(nm[j].astype(np.uint8),np.ones((5,5))).astype(np.float32),(0,0),1.2)[...,None]; out.append((d[j]*k+b*(1-k)).astype(np.uint8))
    while (len(out)-1)%4: out.append(out[-1])
    out=np.stack(out); save(I/f'd4_{t}.mp4',out,6); print(t,n,'gap px',left.sum((1,2)).max(),flush=True); R.append(np.hstack([cv2.resize(out[int(q*(n-1))],(230,406)) for q in (0,.2,.4,.6,.8,1)]))
cv2.imwrite('d4.png',np.vstack(R))
