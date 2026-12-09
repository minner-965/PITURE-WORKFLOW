# mksrc.py : 胶原 job source. Original 1080x1920 30 fps, locked-off camera; the burnt-in title (top) appears after ~1 s, so frame 6 is a clean plate for its box.
# writes s1/src.mp4 (720x1280, title box replaced by frame 6 with a per-frame colour offset) and ComfyUI input jlsrc10.mp4 (every 3rd frame, 360x640, for srcmask.py)
import cv2,numpy as np,subprocess
FF='F:/codex/WHFactory/project/work/mixcut-windows-main/publish/bin/ffmpeg.exe'; I='D:/AnimateSwap/ComfyUI/ComfyUI/input/'
SRC='F:/codex/AnimateSwap工作流/素材/工厂IP_胶原蛋白批次/原片_口播一分钟.mp4'; X0,Y0,X1,Y1=80,130,640,334
v=cv2.VideoCapture(SRC); fr=[]
while 1:
    ok,f=v.read()
    if not ok: break
    fr.append(cv2.resize(f,(720,1280),interpolation=cv2.INTER_AREA))
clean=fr[6].astype(np.float32); m=np.zeros((1280,720),np.float32); m[Y0:Y1,X0:X1]=1; m=cv2.GaussianBlur(m,(0,0),6)[...,None]
ring=np.zeros((1280,720),bool); ring[Y0-22:Y0-8,X0:X1]=True; ring[Y0:Y1,X1+8:X1+22]=True
p1=subprocess.Popen([FF,'-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s','720x1280','-r','30','-i','-','-c:v','libx264','-crf','10','-pix_fmt','yuv420p','s1/src.mp4'],stdin=subprocess.PIPE)
p2=subprocess.Popen([FF,'-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s','360x640','-r','10','-i','-','-c:v','libx264','-crf','8','-pix_fmt','yuv420p',I+'jlsrc10.mp4'],stdin=subprocess.PIPE)
for j,f in enumerate(fr):
    c=clean+(f[ring].astype(np.float32).mean(0)-clean[ring].mean(0)); g=np.clip(f*(1-m)+c*m,0,255).astype(np.uint8)
    p1.stdin.write(g.tobytes())
    if j%3==0: p2.stdin.write(cv2.resize(g,(360,640),interpolation=cv2.INTER_AREA).tobytes())
    if j==900: cv2.imwrite('s1/src_900.png',g)
p1.stdin.close(); p2.stdin.close(); p1.wait(); p2.wait(); print('frames',len(fr))
