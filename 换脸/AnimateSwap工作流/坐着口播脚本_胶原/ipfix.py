# ipfix.py NAME... : the blockified mask sometimes flips on for 1-3 frames and the model leaves that block black; put the real background pixels back -> input/ipfix_NAME.mp4
import sys,cv2,numpy as np; from pathlib import Path
sys.path.insert(0,'.'); import iplip as L,swapseg as w; from clean2 import load,save
def check(t,f=None,src=None):
    f=f or L.swapfile(t); o=load(f); s=load(src or w.I/f'ip1_{t}.mp4'); n=min(len(o),len(s)); p=L.P[t]; hit=[]; B=lambda x:cv2.GaussianBlur(cv2.cvtColor(x,6),(0,0),1.5)
    G=np.stack([B(x) for x in o[:n]]).astype(np.int16); S=np.stack([B(x) for x in s[:n]]).astype(np.int16); dark=(G<32)&(S-G>35); dark[:,p['cap'][0]-4:p['cap'][1]+4]=False
    for j in range(n):
        a,b=max(0,j-9),min(n,j+10); d=dark[j]&(dark[a:b].mean(0)<.6)&(np.median(G[a:b],0)-G[j]>30); k,lb,st,_=cv2.connectedComponentsWithStats(cv2.morphologyEx(d.astype(np.uint8),cv2.MORPH_OPEN,np.ones((9,9))))
        for c in range(1,k):
            x,y,W,H,A=st[c]
            if A/(W*H)>.8 and max(W,H)<200 and min(W,H)>=16:
                ring=np.zeros(d.shape,bool); ring[max(0,y-8):y+H+8,max(0,x-8):x+W+8]=True; ring[max(0,y-2):y+H+2,max(0,x-2):x+W+2]=False
                if np.median(G[j][ring])>110: hit.append((j,int(x),int(y),int(W),int(H)))   # a hole in a bright background, not the dark shirt
    print(t,Path(f).name,n,'black blocks',len(hit),hit[:12],flush=True)
    for j,x,y,W,H in hit:
        m=np.zeros(o.shape[1:3],np.float32); m[max(0,y-16):y+H+16,max(0,x-16):x+W+16]=1; m*=(S[j]>60)|(G[j]<45); m=cv2.GaussianBlur(m,(0,0),3)[...,None]; o[j]=np.clip(o[j]*(1-m)+s[j]*m,0,255).astype(np.uint8)
    return o,hit
if __name__=='__main__':
    for t in sys.argv[1:]: o,h=check(t); save(w.I/f'ipfix_{t}.mp4',o,6)
