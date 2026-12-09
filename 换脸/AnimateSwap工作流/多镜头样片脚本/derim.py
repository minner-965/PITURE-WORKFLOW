# derim.py : remove the thin light line SCAIL-2 leaves just outside dark clothes (only the few pixels along the person's edge are touched, the head is left alone)
import cv2,numpy as np
E=lambda k:cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(k,k)); G=lambda x,s:cv2.GaussianBlur(x,(0,0),s)
def derim(a,m):
    out=[]
    for f,q in zip(a,m):
        q=q.astype(np.uint8); L=cv2.cvtColor(f,cv2.COLOR_BGR2GRAY).astype(np.float32); core=cv2.erode(q,E(9)).astype(np.float32); fl=f.astype(np.float32)
        inL=G(L*core,5)/(G(core,5)+1e-4); dark=np.clip((85-inL)/25,0,1)*(G(core,5)>.02)
        band=cv2.dilate(q,E(7)).astype(bool)&~cv2.erode(q,E(5)).astype(bool)
        ys=np.where(q.any(1))[0]; band[:ys.min()+int(.16*(1280*.62))]=False if len(ys) else False
        op=cv2.morphologyEx(f,cv2.MORPH_OPEN,E(7)); d=L-cv2.cvtColor(op,6).astype(np.float32); k=G(np.clip((d-8)/10,0,1)*band*dark,.7)[...,None]
        out.append(np.clip(fl*(1-k)+op*k,0,255).astype(np.uint8))
    return np.stack(out)
