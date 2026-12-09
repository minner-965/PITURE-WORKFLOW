# fixmask.py T... : where the per-shot SAM run lost the person (mask area < 60% of the shot median), use the whole-source SAM mask (srcmask.py) mapped into the shot crop
import sys,json,glob,cv2,numpy as np; sys.path.insert(0,'.'); from clean2 import load,save
TAKE={'A':(30,260),'B':(300,650),'C':(700,1270)}; P={p['name']:p for p in json.load(open('s1/plan_jl.json'))}; G=np.load('s1/geo_jl.npz')
m10=load('D:/AnimateSwap/ComfyUI/ComfyUI/output/AnimateSwap/胶原原片人_00001.mp4')[...,0]>127
for t in sys.argv[1:]:
    f=sorted(glob.glob(f'D:/AnimateSwap/ComfyUI/ComfyUI/output/AnimateSwap/坐播遮罩jl_{t}_0*.mp4'))[-1]; m=load(f)[...,0]>127; a=m.reshape(len(m),-1).mean(1); med=np.median(a)
    x,y=TAKE[t]; sp=P[t]['speed']*30; A=G[f'{t}_A'].astype(np.float32); bad=[j for j in range(len(m)) if a[j]<.6*med]
    for i in bad:
        j=min(int(round(x+i/16*sp)),y-1); s=cv2.resize(m10[min(j//3,len(m10)-1)].astype(np.uint8),(720,1280),interpolation=cv2.INTER_NEAREST)
        m[i]|=cv2.warpAffine(s,A,(480,848),flags=cv2.INTER_NEAREST)>0
    out=f.replace('_00001.mp4','_00002.mp4') if f.endswith('_00001.mp4') else f[:-9]+'%05d.mp4'%(int(f[-9:-4])+1)
    save(out,np.repeat(m[...,None]*255,3,3).astype(np.uint8),8); b=m.reshape(len(m),-1).mean(1); print(t,'patched',len(bad),'area min/median',round(float(b.min()),3),round(float(np.median(b)),3),'->',out[-22:])
