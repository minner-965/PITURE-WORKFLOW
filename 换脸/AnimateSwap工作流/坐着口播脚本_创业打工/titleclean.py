# titleclean.py : the source's top title is burnt in for the whole clip; LaMa (big-lama.pt, already used by ipbg) removes only its strokes on one reference frame -> s1/clean.png
import cv2,numpy as np,sys
def lama(img,hole):   # same call as ipbg.lama
    import torch
    L=torch.jit.load('D:/AnimateSwap/models_extra/lama/big-lama.pt',map_location='cpu').eval(); h,w_=img.shape[:2]; H8,W8=(h+7)//8*8,(w_+7)//8*8
    x=np.pad(cv2.cvtColor(img,cv2.COLOR_BGR2RGB),((0,H8-h),(0,W8-w_),(0,0)),mode='edge'); m=np.pad(hole,((0,H8-h),(0,W8-w_)),mode='edge')
    with torch.no_grad(): y=L(torch.from_numpy(x).permute(2,0,1)[None].float()/255,torch.from_numpy((m>0).astype(np.float32))[None,None])
    return cv2.cvtColor((y[0].permute(1,2,0).numpy()*255).clip(0,255).astype(np.uint8)[:h,:w_],cv2.COLOR_RGB2BGR)
REF=int(sys.argv[1]) if len(sys.argv)>1 else 900; BOX=[(70,136,380,194),(200,186,482,244)]   # the two title lines, 720x1280 coords
v=cv2.VideoCapture('s1/src.mp4'); v.set(cv2.CAP_PROP_POS_FRAMES,REF); ok,f=v.read()
m=np.zeros(f.shape[:2],np.uint8)
for x0,y0,x1,y1 in BOX: m[y0:y1,x0:x1]=1
out=lama(f,m); cv2.imwrite('s1/clean.png',out); cv2.imwrite('s1/clean_mask.png',m*255)
cv2.imwrite('s1/clean_cmp.jpg',np.vstack([f[80:300],cv2.cvtColor(m*255,cv2.COLOR_GRAY2BGR)[80:300],out[80:300]]))
print('mask px',int(m.sum()))
