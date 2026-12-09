import sys,glob; sys.path.insert(0,'.')
import cv2,numpy as np,shead; from clean2 import load,save,I,O
Z=1080/704
def stitch(t,full,h,fm=None):
    r=np.load(f'sh_{t}.npy'); M=shead.mats(r); CW,CH=shead.CW,shead.CH; n=min(len(full),len(h)); out=[]; cy=int(CH*shead.FY)
    m=np.zeros((CH,CW),np.float32); cv2.ellipse(m,(CW//2,cy-5),(150,185),0,0,360,1,-1); m=cv2.GaussianBlur(m,(0,0),16)   # both passes share pose and clothes: one soft oval round head and neck
    pm=[load(sorted(O.glob(f'maskA_{k}{t}_0000?.mp4'))[-1])[...,0]>127 for k in 'pq']   # G3 only: wall lettering behind the head, keep the paste close to the person
    ring=(m>.05)&(m<.6); drv=load(I/f'sh_{t}.mp4')
    d=np.mean([cv2.cvtColor(drv[j],cv2.COLOR_BGR2LAB).astype(np.float32)[ring].mean(0)-cv2.cvtColor(h[j],cv2.COLOR_BGR2LAB).astype(np.float32)[ring].mean(0) for j in range(0,n,3)],0); print(t,'colour shift',d.round(1))
    for j in range(n):
        f=cv2.resize(full[j],None,fx=Z,fy=Z,interpolation=cv2.INTER_LANCZOS4); q=cv2.cvtColor(np.clip(cv2.cvtColor(h[j],cv2.COLOR_BGR2LAB)+d,0,255).astype(np.uint8),cv2.COLOR_LAB2BGR)
        K=np.linalg.inv(np.vstack([M[j],[0,0,1]]))[:2]*Z; sz=(f.shape[1],f.shape[0]); W=cv2.warpAffine(q,K,sz,flags=cv2.INTER_LANCZOS4); u=(pm[0][j]|pm[1][j]).astype(np.uint8); u=cv2.GaussianBlur(cv2.dilate(u,np.ones((23,23))).astype(np.float32),(0,0),4); u=u if t=='G3' else 1; a=cv2.warpAffine(m*u,K,sz)[...,None]; out.append(np.clip(f*(1-a)+W*a,0,255).astype(np.uint8))
    return np.stack(out),r*Z
def sheet(t,rows,r):
    R=[]
    for s in rows:
        c=[]
        for q in (0,.2,.4,.6,.8,1):
            j=int(q*(len(s)-1)); f=s[j]; f=f if f.shape[1]==1080 else cv2.resize(f,None,fx=1080/f.shape[1],fy=1080/f.shape[1],interpolation=cv2.INTER_CUBIC); x,y,w=r[j]; p=cv2.copyMakeBorder(f,400,400,400,400,cv2.BORDER_REPLICATE); y0=int(y-w*1.2)+400; x0=int(x-w*1.2)+400; c.append(cv2.resize(p[y0:y0+int(w*3),x0:x0+int(w*2.4)],(330,412)))
        R.append(np.hstack(c))
    cv2.imwrite(f'ss_{t}.png',np.vstack(R))
if __name__=='__main__':
    for x in sys.argv[1:]:
        t,f=x.split('='); full=load(O/f); h=load(sorted(glob.glob(str(O/f'SCAIL_{t}_sh_512_h364_0000?.mp4')))[-1]); o,r=stitch(t,full,h); save(f'ss_{t}.mp4',o,12); sheet(t,(full,o),r)
