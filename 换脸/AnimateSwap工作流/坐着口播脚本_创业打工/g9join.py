import sys; sys.path.insert(0,'.')
import numpy as np,cv2; from clean2 import load,save,I
a,b=load(I/'d5_G9a.mp4'),load(I/'d5_G9b.mp4'); o=list(a[:11])
for j in range(11,15): w=(j-10)/5; o.append((a[j]*(1-w)+b[j-11]*w).astype(np.uint8))
o+=list(b[4:66]); o=np.stack(o)[:77]; d=load(I/'d2_G9.mp4')[:77]; w=np.zeros((848,480,1),np.float32); w[:105]=1; w[105:125]=np.linspace(1,0,20)[:,None,None]; o=(o*(1-w)+d*w).astype(np.uint8); D3=load(I/'d3_G9.mp4')[:77]; v=np.clip((470-np.arange(848))/30,0,1)[:,None,None]
for j in range(18): q=v*min(1,(18-j)/4); o[j]=(o[j]*(1-q)+D3[j]*q).astype(np.uint8)
print(len(o)); save(I/'d5_G9.mp4',o,5)
cv2.imwrite('a.png',np.vstack([np.hstack([o[j] for j in r]) for r in ((2,6,10,12,14),(22,34,46,60,74))]))
