import sys; sys.path.insert(0,'.')
import cv2,numpy as np,subprocess; from PIL import Image,ImageDraw,ImageFont; from clean2 import load,I,O; from swapseg import FF
D='F:/codex/AnimateSwap工作流/素材/人脸相似度测试/'; F=ImageFont.truetype('C:/Windows/Fonts/msyhbd.ttc',30)
N=['1 你看到的那版','2 放大重画（原模型）','3 SCAIL-2 直接出','4 SCAIL-2 + 脸部重画']
def bar(w,ts,h=54):
    im=Image.new('RGB',(w,h),'white'); d=ImageDraw.Draw(im); k=w//len(ts)
    for i,t in enumerate(ts): d.text((i*k+10,8),t,font=F,fill='black')
    return np.array(im)[...,::-1]
ph=cv2.imread(str(I/'yp0090_160.png')); ph2=cv2.imread(str(I/'yp_half_364.png'))
big=[]
for t,f,n in (('F1','SCAIL_F1_c2_704_one_00001.mp4','全身镜头'),('G4','SCAIL_G4_c2_704_00001.mp4','手势镜头')):
    S=[load(I/f'p2_{t}.mp4'),load(f'st_{t}.mp4'),load(O/f),load(f'ss_{t}.mp4')]; r0=np.load(f'head_{t}.npy')*2.25; r1=np.load(f'sh_{t}.npy')*1080/704; R=[r0,r0,r1,r1]; m=min(map(len,S)); out=[]
    for j in range(m):
        A=[];B=[]
        for s,r in zip(S,R):
            g=s[j]; g=cv2.resize(g,(1080,round(g.shape[0]*1080/g.shape[1])),interpolation=cv2.INTER_CUBIC); A.append(cv2.resize(g,(480,848),interpolation=cv2.INTER_AREA)); x,y,w=r[j]; w=np.median(r[:,2]); p=cv2.copyMakeBorder(g,400,400,400,400,cv2.BORDER_REPLICATE); y0=int(y-w*1.15)+400; x0=int(x-w*1.2)+400; B.append(cv2.resize(p[y0:y0+int(w*2.4),x0:x0+int(w*2.4)],(480,480),interpolation=cv2.INTER_CUBIC))
        out.append(np.vstack([bar(1920,N),np.hstack(A),np.hstack(B)]))
    a=np.stack(out+out+out); h=a.shape[1]; subprocess.run([FF,'-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s',f'1920x{h}','-r','16','-i','-','-c:v','libx264','-crf','16','-pix_fmt','yuv420p',D+f'四种对比_{n}.mp4'],input=np.ascontiguousarray(a).tobytes(),check=True)
    h=len(out); P1=cv2.resize(ph[330:330+420,150:150+420],(480,480)) 
    k=ph2.shape[0]/848; P2=cv2.resize(ph2[int(120*k):int(520*k),int(30*k):int(430*k)],(480,480))
    big+= [bar(2880,[n+'：杨平照片（坐）','杨平照片（站）']+N)]+[np.hstack([P1,P2,out[q][-480:]]) for q in (0,h//2,h-1)]
    c=[cv2.resize(z,(140,254)) for z in S[2][::2]]; 
    while len(c)%14: c.append(c[0]*0)
    cv2.imwrite(f'all_{t}.png',np.vstack([np.hstack(c[i:i+14]) for i in range(0,len(c),14)]))
cv2.imencode('.jpg',np.vstack(big),[1,92])[1].tofile(D+'四种对比_人脸.jpg')
cv2.imwrite('four.png',cv2.resize(np.vstack(big),None,fx=.6,fy=.6,interpolation=cv2.INTER_AREA))
a=cv2.imread('all_F1.png');b=cv2.imread('all_G4.png'); cv2.imwrite('allfr.png',np.vstack([a,b]))
