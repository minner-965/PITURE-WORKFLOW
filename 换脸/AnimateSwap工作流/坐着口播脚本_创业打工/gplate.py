# global clean background of the seated source, in the coordinates of clean frame 40: median of every aligned source frame where neither the person, the top title nor the caption covers the pixel
import sys; sys.path.insert(0,'.'); import cv2,numpy as np; from clean2 import load
z=np.load('s1/geo_ip2.npz'); IX=z['all_idx']; HA=z['all_H']; INL=z['all_inl']
m10=load('D:/AnimateSwap/ComfyUI/ComfyUI/output/AnimateSwap/坐播原片人_00001.mp4')[...,0]>127
v=cv2.VideoCapture('s1/src.mp4'); fr={}; j=0
while 1:
    ok,f=v.read()
    if not ok: break
    if j%3==0: fr[j]=f
    j+=1
E=cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(61,61))   # spiky hair tips stick out of the SAM mask
area=m10.reshape(len(m10),-1).mean(1); med_a=np.median(area); use=[k for k in range(len(IX)) if INL[k]>=30 and k<len(m10) and .7*med_a<area[k]<1.4*med_a]   # drop frames where a screenshot covers the person
N=len(use); F=np.lib.format.open_memmap('s1/gp_f.npy','w+',np.uint8,(N,1280,720,3)); V=np.lib.format.open_memmap('s1/gp_v.npy','w+',bool,(N,1280,720))
for i,k in enumerate(use):
    j=IX[k]; f=fr[j]; ok=~(cv2.dilate(cv2.resize(m10[k].astype(np.uint8),(720,1280),interpolation=cv2.INTER_NEAREST),E)>0)
    if j>62: ok[40:215,30:515]=False          # burnt-in title
    ok[700:1280]=False                          # burnt-in caption band
    Hi=cv2.invertAffineTransform(HA[k].astype(np.float32))
    F[i]=cv2.warpAffine(f,Hi,(720,1280),flags=cv2.INTER_LINEAR,borderMode=cv2.BORDER_CONSTANT)
    V[i]=cv2.warpAffine(ok.astype(np.uint8),Hi,(720,1280),flags=cv2.INTER_NEAREST,borderValue=0)>0
plate=np.zeros((1280,720,3),np.uint8); cnt=np.zeros((1280,720),np.int32)
for r in range(0,1280,40):
    f=F[:,r:r+40].astype(np.float32); vv=V[:,r:r+40]; f[~vv]=np.nan; cnt[r:r+40]=vv.sum(0)
    with np.errstate(all='ignore'): p=np.nanmedian(f,0)
    plate[r:r+40]=np.nan_to_num(p).astype(np.uint8)
np.save('s1/gplate.npy',plate); np.save('s1/gcount.npy',cnt)
print('frames',N,'never seen',round(float((cnt==0).mean()),3),'seen<5',round(float((cnt<5).mean()),3))
cv2.imwrite('s1/gplate.jpg',np.hstack([plate,cv2.cvtColor(np.clip(cnt*4,0,255).astype(np.uint8),cv2.COLOR_GRAY2BGR)]))
