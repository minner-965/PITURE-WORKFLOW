# driving clips: person of the Wan swap (hands complete, no captions) over the sharper cleaned source background; reference photo scaled to each shot
import sys,glob; sys.path.insert(0,'.')
import cv2,numpy as np,shead; from clean2 import load,save,I,O
new=lambda t:sorted(x for x in glob.glob(str(O/f'分镜2_{t}_0000?.mp4')) if 'audio' not in x)[-1]
SRC={'F2':new('F2'),'F3':I/'p4_F3.mp4','G9':new('G9'),'G2':new('G2'),'G3':I/'p2_G3.mp4'}
ph=cv2.imread(str(I/'yp_full_364.png')); X,Y,Wf=537+149,417+149,298.; R=[]
for t in sys.argv[1:] or SRC:
    a=load(SRC[t]); c=load(I/f'c2_{t}.mp4'); m=load(I/f'm2_{t}.mp4')[...,0]; n=min(len(a),len(c)); print(t,SRC[t],len(a),len(c))
    d=[]
    for j in range(n):
        k=cv2.GaussianBlur(cv2.dilate(m[j],np.ones((9,9))),(0,0),4).astype(np.float32)[...,None]/255; d.append((a[j]*k+c[j]*(1-k)).astype(np.uint8))
    while (len(d)-1)%4: d.append(d[-1])
    d=np.stack(d); save(I/f'd2_{t}.mp4',d,6); big=np.stack([cv2.resize(f,(725,1280))[:,10:714] for f in d]); r=shead.track(big); x,y,w=np.median(r,0); s=w/Wf
    ref=cv2.warpAffine(ph,np.float32([[s,0,x-X*s],[0,s,y-Y*s]]),(704,1280),flags=cv2.INTER_AREA,borderMode=cv2.BORDER_REPLICATE); cv2.imwrite(str(I/f'ref_{t}.png'),ref)
    R.append(np.hstack([cv2.resize(ref,(200,364))]+[cv2.resize(big[int(q*(n-1))],(200,364)) for q in (0,.2,.4,.6,.8,1)]))
cv2.imwrite('d2.png',np.vstack(R))
