# lip4.py prep|run|paste TAG ... : 16->25 fps on the stitched 1080 picture, lip sync on the enlarged face, paste the talking face back
import sys,json,traceback,subprocess,glob; from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
import cv2,numpy as np,seg,lip,swapseg as w; from clean2 import load,I,O; from gpu_slot import gpu_slot
from scipy.ndimage import gaussian_filter1d,median_filter,grey_erosion
CW,CH,K,FY=480,848,2.4,.36; OFF={'G3':.25}; SLOW={'G3':1.09}      # OFF: start later in the shot (s); SLOW: play slower
def wr(p,a,fps=25,crf=10):
    h,wd=a[0].shape[:2]; q=subprocess.Popen([w.FF,'-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s',f'{wd}x{h}','-r',str(fps),'-i','-','-c:v','libx264','-crf',str(crf),'-pix_fmt','yuv420p',str(p)],stdin=subprocess.PIPE)
    for f in a: q.stdin.write(np.ascontiguousarray(f).tobytes())
    q.stdin.close(); assert q.wait()==0
def scene(t): return (seg.F if t[0]=='F' else seg.G)[int(t[1])-1]
def mid(a,b,u,r):
    """in-between frame by two-way optical flow; pixels where the two directions disagree come from the nearer frame"""
    h,wd=a.shape[:2]; s=.5; ga,gb=[cv2.cvtColor(cv2.resize(x,None,fx=s,fy=s,interpolation=cv2.INTER_AREA),6) for x in (a,b)]
    d=cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM); fab=d.calc(ga,gb,None); fba=d.calc(gb,ga,None)
    hh,hw=ga.shape; gx,gy=np.meshgrid(np.arange(hw,dtype=np.float32),np.arange(hh,dtype=np.float32))
    err=np.linalg.norm(fab+cv2.remap(fba,gx+fab[...,0],gy+fab[...,1],1,borderMode=cv2.BORDER_REPLICATE),axis=2)
    U=lambda f:cv2.resize(f,(wd,h))/s; X,Y=np.meshgrid(np.arange(wd,dtype=np.float32),np.arange(h,dtype=np.float32)); F,B=U(fab),U(fba)
    A=cv2.remap(a,X-u*F[...,0],Y-u*F[...,1],1,borderMode=cv2.BORDER_REPLICATE).astype(np.float32); C=cv2.remap(b,X-(1-u)*B[...,0],Y-(1-u)*B[...,1],1,borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
    m=A*(1-u)+C*u; bad=cv2.dilate(((err>2.5)|(np.linalg.norm(fab,axis=2)>30)).astype(np.uint8),np.ones((9,9))); x0,x1,y0,y1=[max(0,int(q*s)) for q in (r[0]-.8*r[2],r[0]+.8*r[2],r[1]-r[2],r[1]+r[2])]
    if bad[y0:y1,x0:x1].mean()>.03 or bad.mean()>.25: return a if u<.5 else b      # head not trackable: keep a real frame whole
    bad=cv2.GaussianBlur(cv2.resize(bad.astype(np.float32),(wd,h)),(0,0),5)[...,None]
    return np.clip(m*(1-bad)+(a if u<.5 else b)*bad,0,255).astype(np.uint8)
def base(t):
    """25 fps base frames for the shot and the face track on them"""
    v=load(f'ss_{t}.mp4'); r=np.load(f'sh_{t}.npy')*(1080/704); n=round((scene(t)[3]-scene(t)[2])*25); out=[]; R=[]
    for k in range(n):
        x=min((k/25/SLOW.get(t,1)+OFF.get(t,0))*16,len(v)-1); j=int(x); u=x-j; j2=min(j+1,len(v)-1)
        out.append(v[j] if u<.06 else v[j2] if u>.94 else mid(v[j],v[j2],u,r[min(j,len(r)-1)])); R.append(r[min(j,len(r)-1)]*(1-u)+r[min(j2,len(r)-1)]*u)
    return out,np.array(R)
def mats(R): return [np.float32([[s,0,CW/2-x*s],[0,s,CH*FY-y*s]]) for x,y,s in ((x,y,CW/(q*K)) for x,y,q in R)]
def prep(t):
    b,R=base(t); np.save(f'l4_{t}.npy',R); wr(f'l4b_{t}.mp4',b,crf=6); c=[cv2.warpAffine(f,m,(CW,CH),flags=cv2.INTER_AREA if m[0,0]<1 else cv2.INTER_LANCZOS4,borderMode=cv2.BORDER_REPLICATE) for f,m in zip(b,mats(R))]
    wr(I/f'l4c_{t}.mp4',c,crf=6); print(t,len(b),'face in lip input',round(CW/K),'scale',round(float(CW/(np.median(R[:,2])*K)),2),flush=True)
def paste(t,mode='low'):
    b=load(f'l4b_{t}.mp4'); R=np.load(f'l4_{t}.npy'); drv=load(I/f'l4c_{t}.mp4'); h=load(sorted(glob.glob(str(O/f'口型4_{t}_0000?.mp4')))[-1]); M=mats(R); n=len(b); print(t,'base',n,'lip',len(h)); fw=CW/K; cx,cy=CW/2,CH*FY
    m=np.zeros((CH,CW),np.float32)
    if mode=='low': cv2.ellipse(m,(int(cx),int(cy+.36*fw)),(int(.39*fw),int(.33*fw)),0,0,360,1,-1); m=cv2.GaussianBlur(m,(0,0),.045*fw)
    else: cv2.ellipse(m,(int(cx),int(cy)),(int(.75*fw),int(.95*fw)),0,0,360,1,-1); m=cv2.GaussianBlur(m,(0,0),.08*fw)
    # where the face really is in each crop (the crop track is smoothed and lags on fast moves); side views fade the paste out
    cas=cv2.CascadeClassifier(cv2.data.haarcascades+'haarcascade_frontalface_alt2.xml'); D=np.full((n,2),np.nan)
    for j in range(n):
        q=[q for q in cas.detectMultiScale(cv2.cvtColor(drv[j],6),1.05,4,minSize=(int(.7*fw),)*2) if abs(q[0]+q[2]/2-cx)<.5*fw and abs(q[1]+q[3]/2-cy)<.5*fw]
        if q: q=min(q,key=lambda q:abs(q[2]-fw)); D[j]=(q[0]+q[2]/2-cx,q[1]+q[3]/2-cy)
    ok=~np.isnan(D[:,0]); far=np.array([np.abs(np.where(ok)[0]-j).min() for j in range(n)])
    for k in (0,1): D[:,k]=gaussian_filter1d(median_filter(np.interp(np.arange(n),np.where(ok)[0],D[ok,k]),3,mode='nearest'),.6)
    # line the generated face up with the base one on eyes and nose (the mouth is free to move)
    ez=np.zeros((CH,CW),np.uint8); ez[int(cy-.35*fw):int(cy+.12*fw),int(cx-.42*fw):int(cx+.42*fw)]=255; ms=np.zeros((n,2)); cc=np.zeros(n); lab=np.zeros((n,3)); ring=(m>.05)&(m<.7)
    for j in range(n):
        q=h[min(j,len(h)-1)]; gd,gq=cv2.cvtColor(drv[j],6),cv2.cvtColor(q,6); ux,uy=D[j]; y0,y1,x0,x1=int(uy+cy-.32*fw),int(uy+cy+.16*fw),int(ux+cx-.36*fw),int(ux+cx+.36*fw); P=30; ez[:]=0; ez[y0:y1,x0:x1]=255
        res=cv2.matchTemplate(gq[y0-P:y1+P,x0-P:x1+P],gd[y0:y1,x0:x1],cv2.TM_CCOEFF_NORMED); _,cc[j],_,loc=cv2.minMaxLoc(res); t0=np.float32([loc[0]-P,loc[1]-P]); W=np.float32([[1,0,t0[0]],[0,1,t0[1]]])
        try:
            _,W=cv2.findTransformECC(gd,gq,W,cv2.MOTION_TRANSLATION,(3,40,1e-4),ez,5); ms[j]=W[:,2] if np.abs(W[:,2]-t0).max()<4 else t0
        except cv2.error: ms[j]=t0
        lab[j]=cv2.cvtColor(drv[j],cv2.COLOR_BGR2LAB).astype(np.float32)[ring].mean(0)-cv2.cvtColor(q,cv2.COLOR_BGR2LAB).astype(np.float32)[ring].mean(0)
    for k in (0,1): ok=~np.isnan(ms[:,k]); ms[:,k]=gaussian_filter1d(np.interp(np.arange(n),np.where(ok)[0],ms[ok,k]),.5)
    lab=gaussian_filter1d(lab,4,axis=0); wt=np.clip((cc-.70)/.06,0,1)*(far<=2)  if t!='F3' else np.array([0. if 38<=j<=47 else 1. for j in range(n)]); print(cc.round(2).tolist() if t=='F3' else ''); wt=gaussian_filter1d(grey_erosion(wt,3),1); print('  paste faded out at',np.where(wt<.5)[0].tolist(),'face shift max',np.abs(D).max(0).round(1)); print('  match min',cc.min().round(2),'at',cc.argmin(),'offset px max',np.abs(ms).max(0).round(1),'mean',np.abs(ms).mean(0).round(1),'colour',lab.mean(0).round(1)); out=[]
    for j in range(n):
        q=cv2.cvtColor(np.clip(cv2.cvtColor(h[min(j,len(h)-1)],cv2.COLOR_BGR2LAB)+lab[j],0,255).astype(np.uint8),cv2.COLOR_LAB2BGR); S=np.float32([[1,0,-ms[j,0]],[0,1,-ms[j,1]]])
        V=np.linalg.inv(np.vstack([M[j],[0,0,1]])); T=(V@np.vstack([S,[0,0,1]]))[:2]; sz=(b.shape[2],b.shape[1]); W=cv2.warpAffine(q,T,sz,flags=cv2.INTER_LANCZOS4); a=wt[j]*cv2.warpAffine(m,(V@np.array([[1,0,D[j,0]],[0,1,D[j,1]],[0,0,1]]))[:2],sz)[...,None]; out.append(np.clip(b[j]*(1-a)+W*a,0,255).astype(np.uint8))
    wr(f'l4o_{t}_{mode}.mp4',out,crf=8); return out
if __name__=='__main__':
    c,*T=sys.argv[1:]
    if c=='prep': [prep(t) for t in T]
    elif c=='paste': [paste(*t.split(':')) for t in T]
    else:
        try:
            J=[]
            for t in T: g=lip.prep(t,f'l4c_{t}.mp4'); g['311']['inputs']['filename_prefix']=f'AnimateSwap/口型4_{t}'; J.append((t,g))
            with gpu_slot('comfyui_swap-分镜对口型'):
                w.start()
                for t,g in J: w.run('lip4_'+t,g)
                w.free()
            w.log('LIP4 DONE')
        except BaseException: w.log(traceback.format_exc()); w.log('LIP4 DONE failed')
