import sys; sys.path.insert(0,'.')
import cv2,numpy as np,glob,subprocess,seg; from clean2 import load,O,I; from lip import DUB; from swapseg import FF
for p,L,name in (('G',seg.G,'化妆品流程_手势'),('F',seg.F,'出口代工_全身')):
    fr=[]; end=L[-1][3]; cuts=[]
    for i,sc in enumerate(L,1):
        v=load(I/'lw_G3.mp4') if p+str(i)=='G3' else load(sorted(glob.glob(str(O/f'分镜口型_{p}{i}_0000?.mp4')))[-1])
        if p+str(i)=='G1': v[:23]=v[np.round(np.linspace(7,22,23)).astype(int)]
        a,b=round(sc[2]*25),round(sc[3]*25); print(p,i,len(v),b-a); fr.append(v[:b-a]); cuts.append(b)
    a=np.concatenate(fr); out=f'F:/codex/AnimateSwap工作流/素材/{name}/对口型_干净版.mp4'
    subprocess.run([FF,'-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s','480x848','-r','25','-i','-','-i',str(DUB[p]),'-af','apad','-t',str(len(a)/25),'-c:v','libx264','-crf','10','-pix_fmt','yuv420p','-c:a','aac','-b:a','192k',out],input=np.ascontiguousarray(a).tobytes(),check=True)
    idx=sorted(set(list(range(0,len(a),12))+[c-1 for c in cuts]+[c for c in cuts if c<len(a)])); c=[cv2.resize(a[i],(210,371),interpolation=cv2.INTER_AREA) for i in idx]
    while len(c)%12: c.append(c[0]*0)
    cv2.imwrite(f'j_{p}.png',np.vstack([np.hstack(c[i:i+12]) for i in range(0,len(c),12)])); print(len(a),cuts)
