# head.py: second pass on an enlarged head-and-shoulders crop, so the face is as big as in the approved film
import sys,json,traceback; from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
import cv2,numpy as np; from clean2 import load,save,I,O
from scipy.ndimage import median_filter,gaussian_filter1d
K=2.75; FY=.34
def track(t):
    a=load(I/f'p2_{t}.mp4'); n=len(a); mo=load(O/f'maskout_{t}_00001.mp4')[...,0]>127; c=cv2.CascadeClassifier(cv2.data.haarcascades+'haarcascade_frontalface_alt2.xml'); r=np.full((n,3),np.nan)
    for j,f in enumerate(a):
        m=mo[min(j,len(mo)-1)]; d=[q for q in c.detectMultiScale(cv2.cvtColor(f,6),1.05,4,minSize=(36,36)) if m[int(q[1]+q[3]/2),int(q[0]+q[2]/2)]]
        if len(d): x,y,w,h=max(d,key=lambda q:q[2]); r[j]=x+w/2,y+h/2,w
    ok=~np.isnan(r[:,0]); print(t,'faces found',ok.sum(),'/',n,'width',np.nanmedian(r[:,2]))
    for k in range(3): r[:,k]=np.interp(np.arange(n),np.where(ok)[0],r[ok,k]); r[:,k]=gaussian_filter1d(median_filter(r[:,k],9,mode='nearest'),4,mode='nearest')
    return r
def mats(r):
    out=[]
    for x,y,w in r:
        s=480/(w*K); out.append(np.float32([[s,0,240-x*s],[0,s,848*FY-y*s]]))
    return out
def crop(a,M,interp=cv2.INTER_LANCZOS4,border=cv2.BORDER_REPLICATE): return np.stack([cv2.warpAffine(f,m,(480,848),flags=interp,borderMode=border) for f,m in zip(a,M)])
def prep(t):
    r=track(t); M=mats(r); np.save(f'head_{t}.npy',r)
    raw,c2,p2,m2=[load(I/f'{k}_{t}.mp4')[:len(M)] for k in ('raw','c2','p2','m2')]; mo=load(O/f'maskout_{t}_00001.mp4')[:len(M)]
    save(I/f'hraw_{t}.mp4',crop(raw,M)); save(I/f'hA_{t}.mp4',crop(c2,M)); save(I/f'hAm_{t}.mp4',crop(m2,M,cv2.INTER_LINEAR,cv2.BORDER_CONSTANT),4)
    save(I/f'hB_{t}.mp4',crop(p2,M)); cm=crop(mo,M,cv2.INTER_LINEAR,cv2.BORDER_CONSTANT); z=np.zeros((848,480),np.uint8); cv2.ellipse(z,(240,int(848*FY)-20),(135,165),0,0,360,255,-1); cm=np.stack([cv2.dilate(q[...,0],np.ones((17,17)))&z for q in cm]); cm=np.stack([cm[max(0,j-3):j+4].max(0) for j in range(len(cm))])
    save(I/f'hBm_{t}.mp4',np.repeat(cm[...,None],3,3),4)
if __name__=='__main__':
    import swapseg as w,swap2; from gpu_slot import gpu_slot
    try:
        J=[a.split(':') for a in sys.argv[1:]]
        for t in {j[0] for j in J}: prep(t)
        with gpu_slot('comfyui_swap-脸部放大重画'):
            w.start()
            for t,v,ref in J:
                g=swap2.graph(t); g['2']['inputs']['video']=f'hraw_{t}.mp4'; g['200']['inputs']['video']=f'h{v}_{t}.mp4'; g['201']['inputs']['video']=f'h{v}m_{t}.mp4'
                g['5']['inputs']['image']=ref; g['31']['inputs']['text']='一位中国男士对着镜头讲话，半身近景，短发，眼睛自然睁开，穿着与参考图一致，黑色短袖上衣，面部细节清晰，皮肤纹理真实，真实摄影，光线自然'
                g['40']['inputs']['filename_prefix']=f'AnimateSwap/脸_{v}_{t}_{ref[:-4]}'; w.run(f'head_{t}_{v}_{ref}',g)
            w.free()
        w.log('HEAD DONE')
    except BaseException: w.log(traceback.format_exc()); w.log('HEAD DONE failed')
