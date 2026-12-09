# refbg.py mask|bake TAG ... : swap the white wall behind the reference person for the shot's own dark tone (the white wall leaks as a rim)
import sys; c,*T=sys.argv[1:]; sys.argv=sys.argv[:1]; sys.path.insert(0,'.')
import cv2,numpy as np; from clean2 import load,save,I,O
for t in T:
    im=cv2.imread(str(I/f'ref_{t}.png'))
    if c=='mask': save(I/f'refv_{t}.mp4',np.stack([im]*5),4); continue
    m=(load(sorted(O.glob(f'maskA_r{t}_0000?.mp4'))[-1])[2,...,0]>127).astype(np.uint8); m=cv2.erode(m,np.ones((3,3))); k=cv2.GaussianBlur(m.astype(np.float32),(0,0),1)[...,None]
    d=load(I/f'd5_{t}.mp4')[10]; p=load(sorted(O.glob(f'maskA_{t}d_0000?.mp4'))[-1])[10,...,0]>127; b=cv2.dilate(p.astype(np.uint8),np.ones((41,41)))>0; col=np.median(d[b&~p],0); col=np.minimum(col,95); print(t,'bg',col,'person px',m.sum())
    cv2.imwrite(str(I/f'refb_{t}.png'),(im*k+col*(1-k)).astype(np.uint8))
