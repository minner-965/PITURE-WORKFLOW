# iptone.py : after lip sync, bring every shot's person (face/skin/shirt) to the opening shot's tone; background untouched. writes input/iptone_X.mp4
import sys,cv2,numpy as np; sys.path.insert(0,'.'); import iplip as L,swapseg as w; from clean2 import load
from scipy.ndimage import gaussian_filter1d
import ipfinal as F,lip4
cas=cv2.CascadeClassifier(cv2.data.haarcascades+'haarcascade_frontalface_alt2.xml')
def face_lab(v):
    r=[]
    for f in v[::5]:
        d=cas.detectMultiScale(cv2.cvtColor(f,6),1.08,5,minSize=(90,90))
        if len(d): x,y,W,H=max(d,key=lambda q:q[2]); r.append(cv2.cvtColor(f[y+H//4:y+H*3//4,x+W//5:x+W*4//5],cv2.COLOR_BGR2LAB).reshape(-1,3).astype(np.float32).mean(0))
    return np.median(r,0)
def run():
    V={p['name']:load(F.lip(p['name'])) for p in L.P.values()}; ref=face_lab(V[list(V)[0]]); print('ref',ref.round(1))
    for t,v in V.items():
        d=ref-face_lab(v); d[0]*=.8; print(t,'shift LAB',d.round(1))
        m=load(w.I/f'ipm{L.s.MP}_{t}.mp4')[...,0]>127; n16=len(m); out=[]
        for j,f in enumerate(v):
            q=cv2.GaussianBlur(cv2.resize(m[min(int(j*16/25),n16-1)].astype(np.float32),(f.shape[1],f.shape[0])),(0,0),9)[...,None]
            g=cv2.cvtColor(cv2.cvtColor(f,cv2.COLOR_BGR2LAB).astype(np.float32)+d*q,cv2.COLOR_LAB2BGR) if False else np.clip(cv2.cvtColor(f,cv2.COLOR_BGR2LAB).astype(np.float32)+d*q,0,255).astype(np.uint8)
            out.append(cv2.cvtColor(g,cv2.COLOR_LAB2BGR))
        lip4.wr(w.I/f'iptone{L.s.MP}_{t}.mp4',out,crf=6)
if __name__=='__main__': run()
