# ssfull.py SHOT=MASKTAG=fullframe.mp4 ... : full SCAIL-2 picture at 1080 wide + face track, ready for lip4.py (the head is repainted only once, at the very end, by fhead.py)
import sys; sys.path.insert(0,'.')
import cv2,numpy as np,shead; from clean2 import load,save,I,O; from derim import derim
for x in sys.argv[1:]:
    t,g,f=x.split('='); a=load(O/f); a=derim(a,load(sorted(O.glob(f"maskA_x{g}_0000?.mp4"))[-1])[:len(a),...,0]>127); print(t,end=' '); r=shead.track(a,shead.hint(g,a.shape[2])); np.save(f'sh_{t}.npy',r); k=1080/a.shape[2]; save(f'ss_{t}.mp4',np.stack([cv2.resize(q,None,fx=k,fy=k,interpolation=cv2.INTER_LANCZOS4) for q in a]),10)
