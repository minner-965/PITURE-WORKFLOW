# faces.py TAG n : n big faces evenly over the final shot, upright crops
import sys; sys.path.insert(0,'.')
import cv2,numpy as np,shead; from clean2 import load
for t in sys.argv[2:]:
    n=int(sys.argv[1]); v=load(f'l4o_{t}_fin.mp4'); M=shead.mats(np.load(f'l4_{t}.npy')); J=np.linspace(0,len(v)-1,n).astype(int); c=[cv2.resize(cv2.warpAffine(v[j],M[j],(shead.CW,shead.CH),flags=cv2.INTER_AREA)[110:560,66:446],(266,315)) for j in J]; cv2.imwrite(f'fc_{t}.png',np.vstack([np.hstack(c[i:i+9]) for i in range(0,n,9)]))
