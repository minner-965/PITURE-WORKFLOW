# put the real wall (slogans) of scene G3 back behind the new person
import sys; sys.path.insert(0,'.'); sys.argv=sys.argv[:1]
import cv2,numpy as np,glob
exec(open('patch.py',encoding='utf8').read().split('for t in sys.argv')[0])
src=sorted(glob.glob(str(O/'分镜口型_G3_0000?.mp4')))[-1]; a=load(src); m=load(sorted(glob.glob(str(O/'masklip_G3_0000?.mp4')))[-1])[...,0]>127
bg=load(I/'c2_G3.mp4'); n=len(bg); pm=((load(O/'mask_G3_00001.mp4')[...,0]>127)|(load(O/'maskraw_G3_00001.mp4')[...,0]>127))[:n]
hole=np.stack([cv2.dilate(x.astype(np.uint8),np.ones((25,25)))>0 for x in pm]); P,left=plate(bg,hole); r=a.copy(); pick=[]
for k in range(len(a)):
    c=0.25*16+k/25/1.08*16; per=cv2.dilate(m[k].astype(np.uint8),np.ones((9,9)))>0; best=None
    for j in range(max(0,int(c)-1),min(n,int(c)+3)):
        z=np.zeros((848,480),bool); z[60:520]=1; z&=~per&~left[j]; e=np.abs(a[k][z].astype(float)-P[j][z]).mean()
        if best is None or e<best[0]: best=(e,j)
    if best is None: best=(0,n-1)
    j=best[1]; pick.append(j)
    ok=(~per&~left[j]).astype(np.uint8); ok[560:]=0; ok=cv2.erode(ok,np.ones((9,9)))
    w=cv2.GaussianBlur(ok.astype(np.float32),(0,0),4); w*=np.clip((560-np.arange(848))/40,0,1)[:,None]; w[~ok.astype(bool)]*=.0; w=cv2.GaussianBlur(w,(0,0),1.5)[...,None]
    d=np.clip((a[k][ok>0].astype(float)-P[j][ok>0]).mean(0),-8,8); r[k]=np.clip(a[k]*(1-w)+(P[j]+d)*w,0,255)
print(pick[:56]); save(I/'lw_G3.mp4',r)
import subprocess
cv2.imwrite('w.png',np.hstack([cv2.resize(r[i],(400,707)) for i in (0,12,25,38,53)]))
