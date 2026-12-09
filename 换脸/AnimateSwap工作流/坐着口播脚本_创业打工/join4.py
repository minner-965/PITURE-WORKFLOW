# join4.py : shots -> 1080x1920 25 fps; _排版用 moves each shot down so the head clears the title panel
import sys;sys.path.insert(0,'.')
import cv2,numpy as np,subprocess,seg; from clean2 import load; from lip import DUB; from swapseg import FF
TITLE={'G':6.6,'F':5.04}; TOP=640   # head must start below this line (title panel covers the top third)
def enc(p,fr,dub):
    q=subprocess.Popen([FF,'-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s','1080x1920','-r','25','-i','-','-i',str(dub),'-af','apad','-t',str(len(fr)/25),'-c:v','libx264','-crf','12','-pix_fmt','yuv420p','-c:a','aac','-b:a','192k',p],stdin=subprocess.PIPE)
    for f in fr: q.stdin.write(np.ascontiguousarray(f).tobytes())
    q.stdin.close(); assert q.wait()==0
for p,L,name in (('G',seg.G,'化妆品流程_手势'),('F',seg.F,'出口代工_全身')):
    A=[];B=[]
    for i,sc in enumerate(L,1):
        v=load(f'l4o_{p}{i}_fin.mp4'); r=np.load(f'l4_{p}{i}.npy'); n=round(sc[3]*25)-round(sc[2]*25); assert abs(len(v)-n)<=1,(len(v),n)
        head=np.percentile(r[:,1]-.95*r[:,2],10); d=int(np.clip(TOP-head,0,380)) if sc[2]<TITLE[p]-.2 else 0; print(p,i,n,'head top',round(head),'shift',d)
        if p+str(i)=='F3': v=v[:-1]      # last source frame of this shot is damaged
        for k in range(n):
            f=v[min(k,len(v)-1)]; A.append(f[22:1942]); B.append(cv2.copyMakeBorder(f,d,0,0,0,cv2.BORDER_REPLICATE)[:1920] if d else f[22:1942])
    o=f'F:/codex/AnimateSwap工作流/素材/{name}/对口型_'; enc(o+'干净版.mp4',A,DUB[p]); enc(o+'排版用.mp4',B,DUB[p]); print(name,len(A))
