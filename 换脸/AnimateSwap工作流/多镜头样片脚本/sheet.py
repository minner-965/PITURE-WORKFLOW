# sheet.py out.png cols video... : evenly spaced frames incl. first/last, 1 row each
import sys,cv2,numpy as np
out,n=sys.argv[1],int(sys.argv[2]); rows=[]
for p in sys.argv[3:]:
    c=cv2.VideoCapture(p); fr=[]
    while True:
        ok,f=c.read()
        if not ok: break
        fr.append(f)
    rows.append(np.hstack([cv2.resize(fr[round(i*(len(fr)-1)/(n-1))],(360,636),interpolation=cv2.INTER_AREA) for i in range(n)])); print(p[-30:],len(fr))
cv2.imencode('.png',np.vstack(rows))[1].tofile(out)
