# ipmask.py : SAM person mask per seated shot, then widened in space and held +-4 frames in time, caption band added, background blacked out -> ipm_X.mp4 / ipb_X.mp4
import sys,json,traceback; from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent)); import cv2,numpy as np,ipswap as s,swapseg as w; from gpu_slot import gpu_slot; from clean2 import load,save
O=w.C/'ComfyUI/output/AnimateSwap'; L=lambda c,**k:{'class_type':c,'inputs':k}
def g(t):
    b=s.base; return {'2':L('VHS_LoadVideo',**{**b['2']['inputs'],'video':f'{s.PFX}_{t}.mp4','frame_load_cap':s.P[t]['n16'],'force_rate':0,'custom_width':0,'custom_height':0,'format':'None'}),'9':b['9'],'10':b['10'],'11':b['11'],'12':b['12'],
    '70':L('MaskToImage',mask=['12',0]),'71':L('VHS_VideoCombine',images=['70',0],frame_rate=16.0,loop_count=0,filename_prefix=f'AnimateSwap/坐播遮罩{s.MP}_{t}',format='video/h264-mp4',pix_fmt='yuv420p',crf=8,save_metadata=False,trim_to_audio=False,pingpong=False,save_output=True)}
import os; CAPS=os.environ.get('CAPS','').split(',')
def post(t,H=4,CAP=None):
    f=sorted(O.glob(f'坐播遮罩{s.MP}_{t}_0*.mp4'))[-1]; m=load(f)[...,0]>127; v=load(w.I/f'{s.PFX}_{t}.mp4'); n=len(v); a,b=s.P[t]['cap']; assert len(m)>=n,(len(m),n)
    E=cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(21,21)); q=np.stack([cv2.dilate(x.astype(np.uint8),E) for x in m[:n]])>0
    G=[0]+[(j-1)//4+1 for j in range(1,n)]; K=max(G)+1; z=np.stack([q[[j for j in range(n) if G[j]==k]].any(0) for k in range(K)]); z=np.stack([z[max(0,k-1):k+2].any(0) for k in range(K)]); u=z[G]   # constant inside each group of 4 frames the video model compresses together
    if t in CAPS: u[:,a-8:b+8]=True   # source caption sits on the person: repaint the whole caption band
    h=((u.reshape(n,848//16,16,480//16,16).any((2,4))).repeat(16,1).repeat(16,2))      # 16 px blocks
    save(w.I/f'ipm{s.MP}_{t}.mp4',np.repeat(h[...,None]*255,3,3).astype(np.uint8),4); c=v.copy(); c[h]=0; save(w.I/f'ipb{s.MP}_{t}.mp4',c,4); print(t,n,'mask',round(h.mean(),3),flush=True); return c
if __name__=='__main__':
    T=list(s.P); D=[a for a in sys.argv[1:] if a in T] or T
    if '--post' not in sys.argv:
        with gpu_slot('comfyui_swap-坐着口播遮罩'):
            w.start(); [w.run('mask_'+t,g(t)) for t in D]
    r=[post(t) for t in D]; cv2.imwrite(f's1/mask{s.MP}.png',np.hstack([cv2.resize(c[len(c)//2],(270,477)) for c in r]))
