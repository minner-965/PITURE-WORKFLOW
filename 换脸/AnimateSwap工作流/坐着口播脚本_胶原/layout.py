# move shots down under the opaque title panel so the face clears it: layout.py IN OUT end_frame:pixels ...
import sys,subprocess,cv2,numpy as np
FF='F:/codex/WHFactory/project/work/mixcut-windows-main/publish/bin/ffmpeg.exe'
src,out,*sh=sys.argv[1:]; sh=[tuple(map(int,s.split(':'))) for s in sh]
v=cv2.VideoCapture(src); fr=[]
while True:
    ok,f=v.read()
    if not ok: break
    d=next((p for e,p in sh if len(fr)<e),0)
    fr.append(cv2.copyMakeBorder(f,d,0,0,0,cv2.BORDER_REPLICATE)[:f.shape[0]] if d else f)
h,w=fr[0].shape[:2]
subprocess.run([FF,'-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s',f'{w}x{h}','-r','25','-i','-','-i',src,'-map','0:v','-map','1:a','-c:v','libx264','-crf','10','-pix_fmt','yuv420p','-c:a','copy',out],input=np.ascontiguousarray(np.stack(fr)).tobytes(),check=True); print(len(fr))
