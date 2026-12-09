# halo.py tag src y0 : pull the bright glow on the floor around the new person back to the surrounding floor
import sys; sys.path.insert(0,'.'); A=sys.argv; 
import cv2,numpy as np
from clean2 import load,save,I,O
t,src,y0,dst=A[1],A[2],int(A[3]),A[4]
o=load(I/src); n=len(o); mo=(load(O/f'maskout_{t}_00001.mp4')[...,0]>127)[:n]; z=(load(I/f'm2_{t}.mp4')[...,0]>127)[:n]
G=[]
for j in range(n):
    L=cv2.cvtColor(o[j],cv2.COLOR_BGR2GRAY).astype(np.float32); per=cv2.dilate(mo[j].astype(np.uint8),np.ones((7,7)))>0; zone=cv2.dilate(z[j].astype(np.uint8),np.ones((75,75)))>0
    fl=np.zeros_like(L); fl[y0:]=1
    def nb(w,sx,sy): 
        k=cv2.GaussianBlur(w.astype(np.float32),(0,0),sigmaX=sx,sigmaY=sy)+1e-4; return cv2.GaussianBlur(L*w,(0,0),sigmaX=sx,sigmaY=sy)/k
    ref=nb(fl*(~zone),90,30); cur=nb(fl*(~per),14,14); g=np.clip(ref/np.maximum(cur,1),.55,1); g[:y0]=1
    ramp=np.clip((np.arange(848)-y0)/40,0,1)[:,None]; g=1-(1-g)*ramp*zone; G.append(cv2.GaussianBlur(g.astype(np.float32),(0,0),8))
G=np.stack(G); from scipy.ndimage import gaussian_filter1d
G=gaussian_filter1d(G,2.5,axis=0); r=o.copy()
for j in range(n):
    a=cv2.GaussianBlur((~mo[j]).astype(np.float32),(0,0),1.5); g=1-(1-G[j])*a; r[j]=np.clip(o[j]*g[...,None],0,255)
save(I/dst,r); print(t,G.min())
