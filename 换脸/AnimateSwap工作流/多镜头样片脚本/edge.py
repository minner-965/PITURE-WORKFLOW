# edge.py file f1,f2,f3 x0 y0 x1 y1 out
import sys,cv2,numpy as np
f,js,x0,y0,x1,y1,o=sys.argv[1:]; c=cv2.VideoCapture(f); v=[]
while 1:
    k,i=c.read()
    if not k: break
    v.append(i)
H,W=v[0].shape[:2]; x0,x1=[int(float(q)*W) for q in (x0,x1)]; y0,y1=[int(float(q)*H) for q in (y0,y1)]; print(len(v),W,H)
cv2.imwrite(o,np.hstack([v[min(int(j),len(v)-1)][y0:y1,x0:x1] for j in js.split(',')]))
