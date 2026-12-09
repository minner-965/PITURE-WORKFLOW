# remove caption strokes from the source frames, crop, retime, write clips
import cv2,numpy as np,subprocess,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent)); import seg
from swapseg import FF,I
S=Path(__file__).parent
CROP={'F1':(60,226,593,1048),'F2':(127,226,593,1048),'F3':(80,226,593,1048)}   # drops the top banner and the factory sign
def rd(src,a,b,n,k):
    r=subprocess.run([FF,'-v','error','-ss',str(a),'-t',str(b-a-.01),'-i',str(src),'-vf',f'setpts=(PTS-STARTPTS)*{k},fps=16,tpad=stop_mode=clone:stop=40','-frames:v',str(n),'-f','rawvideo','-pix_fmt','bgr24','-'],capture_output=True,check=True).stdout
    W,H=(576,1024) if 'gest' in str(src) else (720,1280); return np.frombuffer(r,np.uint8).reshape(-1,H,W,3).copy()
def strokes(f,p):
    h=cv2.cvtColor(f,cv2.COLOR_BGR2HSV).astype(int); H,s,v=h[...,0],h[...,1],h[...,2]
    white=(v>215)&(s<45); yel=(H>=18)&(H<=36)&(s>70)&(v>190)
    m=white|yel
    if p=='F': m|=((H>=140)&(H<=178)&(s>90)&(v>110))|((H>=36)&(H<=80)&(s>110)&(v>110))
    return m.astype(np.uint8)*255
def clean(tag,fr,rects):
    p=tag[0]; k=fr.shape[2]/480; out=[]; K=cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(13,13) if p=='F' else (11,11))
    cor=None
    if p=='F':
        x,y,w,h=[int(q*k) for q in (322,796,158,44)]; g=fr[:,y:y+h,x:x+w].min(3).min(0); cor=np.zeros(fr.shape[1:3],np.uint8); cor[y:y+h,x:x+w]=(g>120)*255; cor=cv2.dilate(cor,np.ones((11,11)))
    for i,f in enumerate(fr):
        m=np.zeros(f.shape[:2],np.uint8)
        for (x,y,w,h) in rects:
            if p=='F' and (y==0 or y==800): continue
            x0,y0,x1,y1=[int(q*k) for q in (x-10,y-10,x+w+10,y+h+10)]; x0,y0=max(x0,0),max(y0,0); m[y0:y1,x0:x1]=strokes(f[y0:y1,x0:x1],p)
        m=cv2.dilate(m,K)
        if cor is not None: m|=cor
        out.append(cv2.inpaint(f,m,5,cv2.INPAINT_TELEA))
    return np.stack(out)
if __name__=='__main__':
    for p,src,L in (('F','full.mp4',seg.F),('G','gest.mp4',seg.G)):
        for i,sc in enumerate(L,1):
            tag=f'{p}{i}'; a,b,x,y=sc[:4]; n=seg.frames(x,y); fr=rd(S/src,a,b,n,(y-x)/(b-a)); o=clean(tag,fr,sc[4])
            c=CROP.get(tag)
            if c: X,Y,W,H=c; o=o[:,Y:Y+H,X:X+W]
            H,W=o.shape[1:3]; r=subprocess.run([FF,'-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s',f'{W}x{H}','-r','16','-i','-','-f','lavfi','-i','anullsrc=r=44100:cl=mono','-vf','scale=480:848:force_original_aspect_ratio=increase:flags=lanczos,crop=480:848,setsar=1','-t',str(n/16),'-c:v','libx264','-crf','8','-pix_fmt','yuv420p','-c:a','aac',str(I/f'cl_{tag}.mp4')],input=np.ascontiguousarray(o).tobytes(),check=True); print(tag,n)
