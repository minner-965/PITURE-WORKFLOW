# cut the seated source into shots matched to the dub's sentences, crop closer, remove the top title with the title-free opening frames
import os; PFX=os.environ.get('PFX','ip1'); FACE=float(os.environ.get('FACE','166')); HEAD=float(os.environ.get('HEAD','165'))
import cv2,numpy as np,json,subprocess,wave
from scipy.ndimage import median_filter,gaussian_filter1d
FF='F:/codex/WHFactory/project/work/mixcut-windows-main/publish/bin/ffmpeg.exe'; I='D:/AnimateSwap/ComfyUI/ComfyUI/input/'
w=wave.open('s1/d16.wav'); a=np.frombuffer(w.readframes(w.getnframes()),np.int16).astype(float); r=16000; hop=160
e=np.array([np.sqrt((a[i:i+480]**2).mean()) for i in range(0,len(a)-480,hop)]); e=gaussian_filter1d(e,2); print('dub',len(a)/r)
def quiet(t,d=.3): i=int(t*100); k=int(d*100); j=i-k+np.argmin(e[i-k:i+k]); print(t,'->',round((j*hop+240)/r,2),round(e[j],0)); return (j*hop+240)/r
B=[0]+[quiet(t) for t in (9.49,15.35,20.98,23.12,28.73,32.25)]+[43.92]
S=[('B',1117,1391),('F',1981,2153),('E',1817,1981),('D',1738,1817),('G',2153,2310),('H',683,828),('C',1391,1738)]
v=cv2.VideoCapture('s1/src.mp4'); fr=[]
while 1:
    ok,f=v.read()
    if not ok: break
    fr.append(f)
cas=cv2.CascadeClassifier(cv2.data.haarcascades+'haarcascade_frontalface_alt2.xml'); clean=fr[40]
def hom(f):   # background above/left of the head: clean -> f
    m=np.zeros(f.shape[:2],np.uint8); m[200:430,0:215]=255; m[200:430,500:720]=255; m[0:55,:]=255; m[60:190,520:720]=255
    s=cv2.SIFT_create(1500); k1,d1=s.detectAndCompute(cv2.cvtColor(clean,6),m); k2,d2=s.detectAndCompute(cv2.cvtColor(f,6),m)
    g=[p for p,q in cv2.BFMatcher().knnMatch(d1,d2,k=2) if p.distance<.75*q.distance]
    H,ok=cv2.estimateAffine2D(np.float32([k1[p.queryIdx].pt for p in g]),np.float32([k2[p.trainIdx].pt for p in g]),ransacReprojThreshold=2); return H,int(ok.sum())
P=[]; t16=0; tiles=[]
for k,(n,x,y) in enumerate(S):
    f0,f1=round(B[k]*25),round(B[k+1]*25); d=(f1-f0)/25; N=int(np.ceil(d*16))+1; sp=min((y-x)/30/d,1.0)*30   # source frames per second of output
    idx=[min(int(round(x+i/16*sp)),y-1) for i in range(N)]
    R=[]
    for j in idx[::4]:
        q=cas.detectMultiScale(cv2.cvtColor(fr[j],6),1.05,4,minSize=(130,130))
        if len(q): q=max(q,key=lambda q:q[2]); R.append((q[0]+q[2]/2,q[1]+q[3]/2,q[2]))
    R=np.array(R); cx,fw=np.median(R[:,0]),np.median(R[:,2]); cy=R[:,1].min(); W=min(fw*480/FACE,690); s=480/W; x0=np.clip(cx-W*.5,0,720-W); y0=max(0.,cy-.95*fw-HEAD/s)
    A=np.float32([[s,0,-x0*s],[0,s,-y0*s]]); out=[]
    hs=[hom(fr[j]) for j in idx]; H=np.stack([h[0] for h in hs]); ninl=min(h[1] for h in hs); H=gaussian_filter1d(median_filter(H,(7,1,1),mode='nearest'),2,axis=0,mode='nearest')
    m=np.zeros((1280,720),np.float32); m[48:205,40:505]=1; m=cv2.GaussianBlur(m,(0,0),5)[...,None]
    for j,h in zip(idx,H):
        f=fr[j]; c=cv2.warpAffine(clean,h.astype(np.float32),(720,1280),flags=cv2.INTER_CUBIC,borderMode=cv2.BORDER_REPLICATE).astype(np.float32); ring=np.s_[25:45,60:490]; c+=(f[ring].astype(np.float32).mean((0,1))-c[ring].mean((0,1)))
        g=np.clip(f*(1-m)+c*m,0,255).astype(np.uint8) if j>62 else f
        out.append(cv2.warpAffine(g,A,(480,848),flags=cv2.INTER_AREA if s<1 else cv2.INTER_CUBIC,borderMode=cv2.BORDER_REPLICATE))
    while (len(out)-1)%4 : out.append(out[-1])
    h,wd=out[0].shape[:2]; out=np.stack(out)
    subprocess.run([FF,'-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s','480x848','-r','16','-i','-','-f','lavfi','-i','anullsrc=r=44100:cl=mono','-t',str(len(out)/16),'-c:v','libx264','-crf','8','-pix_fmt','yuv420p','-c:a','aac',I+f'{PFX}_{n}.mp4'],input=out.tobytes(),check=True)
    cap=[round((745-y0)*s),round((840-y0)*s)]
    P.append(dict(name=n,f0=f0,f1=f1,n16=len(out),speed=round(sp/30,3),scale=round(float(s),3),cap=cap)); print(P[-1],'face',round(fw*s),'bg inliers',ninl)
    tiles.append(np.hstack([out[0],out[len(out)//2],out[-1]]))
json.dump(P,open(f's1/plan_{PFX}.json','w'))
T=[cv2.resize(t,None,fx=.5,fy=.5,interpolation=3) for t in tiles]; T.append(T[0]*0); cv2.imwrite(f's1/prep_{PFX}.png',np.vstack([np.hstack(T[:4]),np.hstack(T[4:])]))
