# paste the repainted head back into the full frame at 1080 wide; colour matched to the body shot's neck/face brightness
import sys,glob; sys.path.insert(0,'.')
import cv2,numpy as np; from clean2 import load,save,I,O; import head
Z=2.25
def stitch(t,A,base=None,r=None,keep=.45):
    base=load(I/f'p2_{t}.mp4') if base is None else base; r=np.load(f'head_{t}.npy') if r is None else r; M=head.mats(r); n=min(len(base),len(A),len(M))
    nm=load(sorted(O.glob(f'maskA_{t}_0000?.mp4'))[-1])[...,0]; om=head.crop(load(O/f'maskout_{t}_00001.mp4'),M,cv2.INTER_LINEAR,cv2.BORDER_CONSTANT)[...,0]; old=load(I/f'hB_{t}.mp4')
    e=np.zeros((848,480),np.uint8); cv2.ellipse(e,(240,288),(60,75),0,0,360,255,-1)
    L=lambda f:cv2.cvtColor(f,cv2.COLOR_BGR2LAB).astype(np.float32)
    mo=np.mean([L(old[j])[e>0].mean(0) for j in range(0,n,4)],0); mn=np.mean([L(A[j])[e>0].mean(0) for j in range(0,n,4)],0); d=(mo-mn)*keep; print(t,'face Lab old',mo.round(),'new',mn.round(),'shift',d.round(1))
    out=[]
    for j in range(n):
        f=cv2.resize(base[j],None,fx=Z,fy=Z,interpolation=cv2.INTER_LANCZOS4); q=L(A[j])
        w=np.clip((q[...,0:1]-25)/60,0,1); q=q+d*w   # leave black hair alone
        g=cv2.cvtColor(np.clip(q,0,255).astype(np.uint8),cv2.COLOR_LAB2BGR)
        nh=(nm[j]>127).astype(np.uint8); oh=(om[j]>127).astype(np.uint8)
        z=np.zeros_like(nh); cy=int(848*head.FY); z[:cy+92]=1
        for y in range(cy+92,cy+150): z[y,240-72+(y-cy-92)//2:240+72-(y-cy-92)//2]=1        # neck only, the collar stays the body's own
        m=((cv2.dilate(nh,np.ones((3,3)))|cv2.dilate(oh,np.ones((5,5))))&z).astype(np.float32); m[:,:40]=0; m[:,440:]=0
        m=cv2.GaussianBlur(m,(0,0),1.6); ramp=np.clip((cy+150-np.arange(848))/30,0,1)[:,None]; m=(m*ramp).astype(np.float32)
        K=np.linalg.inv(np.vstack([M[j],[0,0,1]]))[:2]*Z; sz=(f.shape[1],f.shape[0]); W=cv2.warpAffine(g,K,sz,flags=cv2.INTER_LANCZOS4); a=cv2.warpAffine(m,K,sz)[...,None]; out.append(np.clip(f*(1-a)+W*a,0,255).astype(np.uint8))
    return np.stack(out)
if __name__=='__main__':
    for t in sys.argv[1:]:
        A=load(sorted(x for x in glob.glob(str(O/f'脸2_A_{t}_yp160_clean*.mp4')) if 'audio' not in x)[-1]); o=stitch(t,A); save(f'st_{t}.mp4',o,12); b=load(I/f'p2_{t}.mp4')
        R=[]
        for s in (b,o):
            c=[]
            for q in (0,.33,.66,1):
                j=int(q*(len(o)-1)); f=s[j]; f=f if f.shape[0]>900 else cv2.resize(f,None,fx=Z,fy=Z,interpolation=cv2.INTER_CUBIC); x,y,w=np.load(f'head_{t}.npy')[j]*Z; y0=max(int(y-w*1.3),0); x0=max(int(x-w*1.2),0); c.append(cv2.resize(f[y0:y0+int(w*3.2),x0:x0+int(w*2.4)],(420,560)))
            R.append(np.hstack(c))
        cv2.imwrite(f'st_{t}.png',np.vstack(R))
