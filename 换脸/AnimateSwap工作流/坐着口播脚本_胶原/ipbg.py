# ipbg.py [--post] NAME... : stop the blurry white halo. After lip sync + tone, everything outside the person (old source person at that moment OR new person, slightly widened)
# goes back to real pixels (live source where the old person is far, a clean plate of the locked-off shot where he was); only the person and the old caption strip keep the generated pixels. writes input/ipbg{MP}_X.mp4
import sys,traceback; from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent)); import cv2,numpy as np,ipswap as s,swapseg as w,lip4; from gpu_slot import gpu_slot; from clean2 import load
O=w.C/'ComfyUI/output/AnimateSwap'; L=lambda c,**k:{'class_type':c,'inputs':k}
def tone(t): return w.I/(f'iptone{s.MP}_{t}.mp4')
def g(t):   # SAM person mask of the finished (lip-synced, toned) shot, all frames at 25 fps
    b=s.base; return {'2':L('VHS_LoadVideo',**{**b['2']['inputs'],'video':tone(t).name,'frame_load_cap':0,'force_rate':0,'custom_width':0,'custom_height':0,'format':'None'}),'9':b['9'],'10':b['10'],'11':b['11'],'12':b['12'],
    '70':L('MaskToImage',mask=['12',0]),'71':L('VHS_VideoCombine',images=['70',0],frame_rate=25.0,loop_count=0,filename_prefix=f'AnimateSwap/坐播新人{s.MP}_{t}',format='video/h264-mp4',pix_fmt='yuv420p',crf=8,save_metadata=False,trim_to_audio=False,pingpong=False,save_output=True)}
E=lambda r:cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(r,r))
M3=lambda A:np.vstack([A,[0,0,1]]).astype(np.float64)
def geo(t):
    z=np.load(Path(__file__).parent/f's1/geo_{s.PFX}.npz'); A=M3(z[f'{t}_A']); return [A@M3(h) for h in z[f'{t}_H']]   # clean-frame-40 coords -> shot frame (per 16 fps frame)
import os; FILL=os.environ.get('FILL','lama'); _L=[]
def lama(img,hole):
    import torch
    if not _L: _L.append(torch.jit.load('D:/AnimateSwap/models_extra/lama/big-lama.pt',map_location='cpu').eval())
    h,w_=img.shape[:2]; H8,W8=(h+7)//8*8,(w_+7)//8*8
    x=np.pad(cv2.cvtColor(img,cv2.COLOR_BGR2RGB),((0,H8-h),(0,W8-w_),(0,0)),mode='edge'); m=np.pad(hole,((0,H8-h),(0,W8-w_)),mode='edge')
    with torch.no_grad(): y=_L[0](torch.from_numpy(x).permute(2,0,1)[None].float()/255,torch.from_numpy((m>0).astype(np.float32))[None,None])
    y=(y[0].permute(1,2,0).numpy()*255).clip(0,255).astype(np.uint8)[:h,:w_]; return cv2.cvtColor(y,cv2.COLOR_RGB2BGR)
BODY=int(os.environ.get('BODY','7'))
def post(t,R=3,S=14):
    """outside the new person nothing is generated per frame: live source, else the global real background plate (all shots of the source), else ONE static fill per shot
    (median of the generated background = clean building lines, recoloured from the real surroundings) that only follows the camera"""
    H=Path(__file__).parent; out=load(tone(t)); n=len(out); src=load(w.I/f'{s.PFX}_{t}.mp4'); old=load(sorted(O.glob(f'坐播遮罩{s.MP}_{t}_0*.mp4'))[-1])[...,0]>127
    new=load(sorted(O.glob(f'坐播新人{s.MP}_{t}_0*.mp4'))[-1])[...,0]>127; new=new[:n] if len(new)>=n else np.concatenate([new,new[-1:].repeat(n-len(new),0)])
    a,c=s.P[t]['cap']; G=geo(t); gp=np.load(H/f's1/plate_{t}.npy'); gc=(np.load(H/f's1/pcount_{t}.npy')>=3).astype(np.uint8)   # per-take plate (plates.py)
    sm=np.stack([new[max(0,j-2):j+3].mean(0) for j in range(n)])          # person edge averaged over 5 frames: no flicker
    pm=np.stack([cv2.dilate((x>.5).astype(np.uint8),E(9))>0 for x in sm])
    g=out.astype(np.float32); g[pm]=np.nan
    with np.errstate(all='ignore'): med=np.nanmedian(g,0)
    med=np.nan_to_num(med)
    m=len(G)//2; Wm=lambda X:X[:2]
    ref=cv2.warpAffine(gp,Wm(G[m]),(480,848),flags=cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
    rv=cv2.warpAffine(gc,Wm(G[m]),(480,848),flags=cv2.INTER_NEAREST,borderValue=0).astype(np.float32)
    lo=lambda x:cv2.GaussianBlur(x,(0,0),S); okm=(~np.isnan(np.where(pm.all(0),np.nan,0))).astype(np.float32)
    lg=lo(med*okm[...,None])/np.maximum(lo(okm),1e-3)[...,None]; lr=lo(ref*rv[...,None])/np.maximum(lo(rv),1e-3)[...,None]
    if FILL=='lama':    # LaMa (advimman/lama, Apache-2.0, big-lama.pt torchscript) fills what the source never shows, once per shot, from the real plate only
        fill=lama(np.clip(ref,0,255).astype(np.uint8),cv2.dilate((rv<.5).astype(np.uint8),E(5))).astype(np.float32)
    elif FILL=='shift':   # real facade pieces moved in from around the hole, no generated pixels
        d=np.zeros((848,480,3),np.uint8); cv2.xphoto.inpaint(cv2.cvtColor(np.clip(ref,0,255).astype(np.uint8),cv2.COLOR_BGR2Lab),(rv>0).astype(np.uint8)*255,d,cv2.xphoto.INPAINT_SHIFTMAP); fill=cv2.cvtColor(d,cv2.COLOR_Lab2BGR).astype(np.float32)
    else: fill=np.clip(med-lg,-40,40)+lr
    rs=cv2.GaussianBlur(cv2.erode(rv,E(5)),(0,0),3)[...,None]; fill=ref*rs+fill*(1-rs)   # soft seam between real plate and fill                     # static fill of the reference frame
    cv2.imwrite(str(H/f's1/fill{s.MP}_{t}.jpg'),np.hstack([fill,ref*rv[...,None]]).astype(np.uint8))
    cas=cv2.CascadeClassifier(cv2.data.haarcascades+'haarcascade_frontalface_alt2.xml'); fb=[]
    for x in out[::6]:
        q=cas.detectMultiScale(cv2.cvtColor(x,6),1.08,5,minSize=(60,60))
        if len(q): q=max(q,key=lambda q:q[2]); fb.append(q[1]+q[3]*1.15)
    lim=int(np.median(fb)); top=np.zeros((848,480),np.float32); top[:lim]=1; top=cv2.GaussianBlur(top,(0,0),10)[...,None]   # chin/neck line of this shot
    res=[]
    for j in range(n):
        u=j*16/25; k=min(int(u),len(src)-2); f=u-k; live=src[k]*(1-f)+src[k+1]*f
        T=(G[min(k,len(G)-1)]@np.linalg.inv(G[m]))[:2]                                              # camera move from the reference frame to this frame
        bg=cv2.warpAffine(fill,T,(480,848),flags=cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
        o=old[min(int(round(u)),len(old)-1)]
        dirty=cv2.GaussianBlur((cv2.dilate(o.astype(np.uint8),E(41))>0).astype(np.float32),(0,0),4)[...,None]   # wide: the old man's hair tips stick out of his mask
        bgp=live*(1-dirty)+bg*dirty
        keep=cv2.dilate((sm[j]>.5).astype(np.uint8),E(R)).astype(np.float32); keep[a-6:c+6]=np.maximum(keep[a-6:c+6],1)   # old caption strip stays repainted
        mm=cv2.GaussianBlur(keep,(0,0),1.5)[...,None]; nb=out[j]*mm+bgp*(1-mm)
        o2=old[min(int(np.ceil(u)),len(old)-1)]|old[min(int(u),len(old)-1)]                           # both 16 fps neighbours: fast hands stay inside
        body=cv2.dilate((o2|(sm[j]>.5)).astype(np.uint8),E(BODY)).astype(np.float32); body[a-6:c+6]=np.maximum(body[a-6:c+6],1)
        bm=cv2.GaussianBlur(body,(0,0),2)[...,None]; low=out[j]*bm+live*(1-bm)                          # below the head: real source beyond the original man's outline (the model's redrawn band goes)
        res.append(np.clip(nb*top+low*(1-top),0,255).astype(np.uint8))
    lip4.wr(w.I/f'ipbg{s.MP}_{t}.mp4',res,crf=6); print(t,'bg',n,'head band to row',lim,'static fill share',round(float(1-rv.mean()),3),flush=True); return res
if __name__=='__main__':
    T=[a for a in sys.argv[1:] if a in s.P] or list(s.P)
    try:
        if '--post' not in sys.argv:
            with gpu_slot('comfyui_swap-坐着口播新人遮罩'):
                w.start(); [w.run('newmask_'+t,g(t)) for t in T]
        r={t:post(t) for t in T}
        cv2.imwrite(f's1/bg{s.MP}.png',np.hstack([cv2.resize(v[len(v)//2],(270,477)) for v in r.values()])); w.log('IPBG DONE')
    except BaseException: w.log(traceback.format_exc()); w.log('IPBG failed'); raise
