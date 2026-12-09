import sys; sys.path.insert(0,'.')
import cv2,numpy as np; from clean2 import load
out,w,*T=sys.argv[1:]; w=float(w); R=[]
for x in T:
    f,t,*J=x.split(':'); v=load(f.replace('@',t)); r=np.load(f'l4_{t}.npy'); c=[]
    for j in J:
        j=int(j); X,Y,q=r[j]; h=int(q*w); X=int(np.clip(X,h,v.shape[2]-h)); Y=int(max(Y+q*.3,h)); c.append(cv2.resize(v[j][Y-h:Y+h,X-h:X+h],(640,640),interpolation=3))
    R.append(np.hstack(c))
cv2.imwrite(out,np.vstack(R))
