# G9: render 00002 for the fast pan at the start, render 00001 afterwards (00002 later drew a beige hump behind the shoulder); same driver, so the body matches
import sys; sys.path.insert(0,'.')
import numpy as np; from clean2 import load,save,O
a,b=[load(O/f'SCAIL_G9_d5_704_dk_0000{k}.mp4') for k in(1,2)]; A,B=[load(O/f'maskA_xG9_0000{k}.mp4') for k in(1,2)]
F=lambda p,q:np.stack([np.clip(q[j]*(1-w)+p[j]*w,0,255).astype(np.uint8) for j in range(len(b)) for w in [np.clip((j-13)/4,0,1)]])
save(O/'SCAIL_G9_d5_704_mix_00001.mp4',F(a,b),6); save(O/'maskA_xG9_00003.mp4',F(A,B),6)
d=np.abs(a.astype(int)-b).mean((1,2,3)); print(d[8:24].round(1))
