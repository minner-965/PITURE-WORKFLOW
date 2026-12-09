# 创业打工 source (576x1024 upscaled to 720x1280 in s1/src.mp4): cut the seated source into shots matched to the dub's sentences, crop closer, remove the top title with the title-free opening frames
import cv2,numpy as np,json,subprocess,wave
from scipy.ndimage import median_filter,gaussian_filter1d
FF='F:/codex/WHFactory/project/work/mixcut-windows-main/publish/bin/ffmpeg.exe'; I='D:/AnimateSwap/ComfyUI/ComfyUI/input/'
w=wave.open('s1/d16.wav'); a=np.frombuffer(w.readframes(w.getnframes()),np.int16).astype(float); r=16000; hop=160
e=np.array([np.sqrt((a[i:i+480]**2).mean()) for i in range(0,len(a)-480,hop)]); e=gaussian_filter1d(e,2); print('dub',len(a)/r)
def quiet(t,d=.3): i=int(t*100); k=int(d*100); j=i-k+np.argmin(e[i-k:i+k]); print(t,'->',round((j*hop+240)/r,2),round(e[j],0)); return (j*hop+240)/r
B=[0]+[quiet(t) for t in (5.74,12.91)]+[35.28]
S=[('A',0,194),('B',303,504),('C',605,1250)]   # the three seated takes (B-roll and the standing ending left out)
v=cv2.VideoCapture('s1/src.mp4'); fr=[]
while 1:
    ok,f=v.read()
    if not ok: break
    fr.append(f)
cas=cv2.CascadeClassifier(cv2.data.haarcascades+'haarcascade_frontalface_alt2.xml'); clean=cv2.imread('s1/clean.png')   # frame 900 with the burnt-in title removed by LaMa (titleclean.py)
def hom(f):   # background above/left of the head: clean -> f
    m=np.zeros(f.shape[:2],np.uint8); m[0:118,:]=255; m[260:560,0:200]=255; m[260:560,575:720]=255; m[118:255,500:720]=255
    s=cv2.SIFT_create(1500); k1,d1=s.detectAndCompute(cv2.cvtColor(clean,6),m); k2,d2=s.detectAndCompute(cv2.cvtColor(f,6),m)
    g=[p for p,q in cv2.BFMatcher().knnMatch(d1,d2,k=2) if p.distance<.75*q.distance]
    H,ok=cv2.estimateAffine2D(np.float32([k1[p.queryIdx].pt for p in g]),np.float32([k2[p.trainIdx].pt for p in g]),ransacReprojThreshold=2); return H,int(ok.sum())
P=[]; t16=0; tiles=[]; GEO={}
for k,(n,x,y) in enumerate(S):
    f0,f1=round(B[k]*25),round(B[k+1]*25); d=(f1-f0)/25; N=int(np.ceil(d*16))+1; sp=min((y-x)/30/d,1.0)*30   # source frames per second of output
    idx=[min(int(round(x+i/16*sp)),y-1) for i in range(N)]
    R=[]
    for j in idx[::4]:
        q=cas.detectMultiScale(cv2.cvtColor(fr[j],6),1.05,4,minSize=(100,100))
        if len(q): q=max(q,key=lambda q:q[2]); R.append((q[0]+q[2]/2,q[1]+q[3]/2,q[2]))
    R=np.array(R); cx,fw=np.median(R[:,0]),np.median(R[:,2]); cy=R[:,1].min(); W=min(fw*480/166,690); s=480/W; x0=np.clip(cx-W*.5,0,720-W); y0=max(0.,cy-.95*fw-165/s)
    A=np.float32([[s,0,-x0*s],[0,s,-y0*s]]); out=[]
    Hall=np.load(f's1/H_{n}.npy'); H=np.stack([Hall[j-x] for j in idx]); ninl='plates.py'; clean=cv2.imread(f's1/plate_{n}_full.png'); H=gaussian_filter1d(median_filter(H,(7,1,1),mode='nearest'),2,axis=0,mode='nearest')
    m=np.zeros((1280,720),np.float32); m[122:258,58:496]=1; m=cv2.GaussianBlur(m,(0,0),5)[...,None]
    for j,h in zip(idx,H):
        f=fr[j]; c=cv2.warpAffine(clean,h.astype(np.float32),(720,1280),flags=cv2.INTER_CUBIC,borderMode=cv2.BORDER_REPLICATE).astype(np.float32); ring=np.s_[100:116,60:490]; c+=(f[ring].astype(np.float32).mean((0,1))-c[ring].mean((0,1)))
        g=np.clip(f*(1-m)+c*m,0,255).astype(np.uint8) if True else f
        out.append(cv2.warpAffine(g,A,(480,848),flags=cv2.INTER_AREA if s<1 else cv2.INTER_CUBIC,borderMode=cv2.BORDER_REPLICATE))
    while (len(out)-1)%4 : out.append(out[-1]); H=np.concatenate([H,H[-1:]])
    GEO[f'{n}_A']=A; GEO[f'{n}_H']=H   # ipbg: plate (take mid-frame coords) -> 480x848 shot frame
    h,wd=out[0].shape[:2]; out=np.stack(out)
    subprocess.run([FF,'-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s','480x848','-r','16','-i','-','-f','lavfi','-i','anullsrc=r=44100:cl=mono','-t',str(len(out)/16),'-c:v','libx264','-crf','8','-pix_fmt','yuv420p','-c:a','aac',I+f'cy_{n}.mp4'],input=out.tobytes(),check=True)
    cap=[round((748-y0)*s),min(848,round((818-y0)*s))]
    P.append(dict(name=n,f0=f0,f1=f1,n16=len(out),speed=round(sp/30,3),scale=round(float(s),3),cap=cap)); print(P[-1],'face',round(fw*s),'bg inliers',ninl)
    tiles.append(np.hstack([out[0],out[len(out)//2],out[-1]]))
json.dump(P,open('s1/plan_cy.json','w')); np.savez('s1/geo_cy.npz',**GEO)
T=[cv2.resize(t,None,fx=.5,fy=.5,interpolation=3) for t in tiles]; cv2.imwrite('s1/prep.png',np.vstack(T))
