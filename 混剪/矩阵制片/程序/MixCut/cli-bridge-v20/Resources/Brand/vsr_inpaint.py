"""VSR STTN/LaMa CUDA inference with per-frame binary masks.

See VSR运行时.md for pinned upstream, dependencies and limitations.
"""
import sys as _sys
from pathlib import Path as _Path
# The VSR worker runs under an embedded Python whose ._pth file leaves the script folder off sys.path.
if str(_Path(__file__).resolve().parent) not in _sys.path: _sys.path.insert(0, str(_Path(__file__).resolve().parent))
from runtime_paths import path as runtime_path
import hashlib
import json, os, subprocess, sys
from pathlib import Path

ROOT = Path(str(runtime_path('models') / 'vsr-pinned'))
PYTHON = Path(os.environ.get('MIXCUT_VSR_PYTHON') or 'D:/AnimateSwap/ComfyUI/python_embeded/python.exe')
WEIGHTS = {
    'sttn': ('sttn-det/sttn.pth', '25b0c2c30042d82efd1893bd42ec726764262d94115393a1718f8d65d2a7817b'),
    'lama': ('big-lama/big-lama.pt', '7ba7aa7ac37a4d41fdbbeba3a2af7ead18058552997e3a3cd1a3b2210c9e6b4c'),
}

def run(frames, masks, outputs, mode='sttn'):
    """PNG paths, equal length; mask nonzero means repair. Returns per-frame evidence."""
    if mode not in ('sttn', 'lama') or not frames or len(frames) != len(masks) or len(frames) != len(outputs):
        raise ValueError('mode or frame/mask/output counts invalid')
    if len(frames) > 30:
        raise ValueError('at most 30 frames per inference; split long videos into overlapping windows')
    if any(Path(p).suffix.lower() != '.png' for p in outputs):
        raise ValueError('lossless PNG output required')
    from gpu_slot import gpu_slot
    with gpu_slot('MixCut VSR 修补'):
        p = subprocess.run([str(PYTHON), '-X', 'utf8', str(Path(__file__).resolve()), '--worker'], input=json.dumps({'frames':list(map(str,frames)), 'masks':list(map(str,masks)), 'outputs':list(map(str,outputs)), 'mode':mode}), text=True, encoding='utf-8', capture_output=True, timeout=900, creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if p.returncode: raise RuntimeError('VSR failed: '+p.stderr[-3000:])
    return json.loads(p.stdout)

def worker(job):
    sys.path.insert(0, str(ROOT))
    import cv2, numpy as np, torch
    from PIL import Image
    if not torch.cuda.is_available(): raise RuntimeError('CUDA unavailable; refusing CPU fallback')
    name, expected = WEIGHTS[job['mode']]
    weight = ROOT/'backend/models'/name
    with weight.open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != expected:
            raise RuntimeError('VSR 模型权重指纹不符')
    frames = [np.asarray(Image.open(p).convert('RGB')) for p in job['frames']]
    masks = [np.asarray(Image.open(p).convert('L')) > 0 for p in job['masks']]
    shape = frames[0].shape
    if any(f.shape != shape or m.shape != shape[:2] for f,m in zip(frames,masks)): raise ValueError('frame/mask dimensions differ')
    if job['mode']=='sttn':
        from backend.inpaint.sttn.network_sttn import InpaintGenerator
        model=InpaintGenerator().to('cuda').eval()
        model.load_state_dict(torch.load(weight,map_location='cpu',weights_only=True)['netG'])
        # Upstream STTN.inpaint consumes a separate mask for every frame. The public
        # wrapper accepts one shared mask; this adapter supplies changing masks directly.
        union=np.any(np.stack(masks),axis=0)
        if not union.any():
            results=[f.copy() for f in frames]
        else:
            ys,xs=np.nonzero(union)
            # Preserve native detail when the masked region fits a 432x240 window.
            # For larger regions grow the context with the model's aspect ratio.
            rw=max(432,int(xs.max()-xs.min()+1)+160)
            rh=max(240,int(ys.max()-ys.min()+1)+100)
            rw=max(rw,int(np.ceil(rh*1.8))); rh=max(rh,int(np.ceil(rw/1.8)))
            rw=min(rw,shape[1]); rh=min(rh,shape[0])
            x0=max(0,min(shape[1]-rw,int((int(xs.min())+int(xs.max())-rw)/2)))
            y0=max(0,min(shape[0]-rh,int((int(ys.min())+int(ys.max())-rh)/2)))
            fs=np.stack([cv2.resize(f[y0:y0+rh,x0:x0+rw],(432,240)) for f in frames])
            ms=np.stack([cv2.resize(m[y0:y0+rh,x0:x0+rw].astype('uint8'),(432,240),interpolation=cv2.INTER_NEAREST) for m in masks])
            results=_sttn_roi(model,fs,ms,frames,x0,y0,rw,rh,cv2,np,torch)
    else:
        from backend.inpaint.utils.lama_util import prepare_img_and_mask
        model=torch.jit.load(str(weight),map_location='cuda').eval()
        results=[]
        with torch.inference_mode():
            for f,m in zip(frames,masks):
                a,b=prepare_img_and_mask(f,m.astype('uint8')*255,torch.device('cuda'))
                out=model(a,b)[0].permute(1,2,0).cpu().numpy()
                results.append((out[:shape[0],:shape[1]].clip(0,1)*255).astype('uint8'))
    evidence=[]
    for f,m,result,path in zip(frames,masks,results,job['outputs']):
        result=np.asarray(result).astype('uint8'); result[~m]=f[~m]
        target=Path(path); target.parent.mkdir(parents=True,exist_ok=True)
        Image.fromarray(result).save(target)
        check=np.asarray(Image.open(target).convert('RGB'))
        evidence.append({'output':str(target),'masked_fraction':float(m.mean()),'outside_unchanged':bool(np.array_equal(check[~m],f[~m])),'device':torch.cuda.get_device_name(0),'mode':job['mode']})
    return evidence

def _sttn_roi(model,fs,ms,frames,x0,y0,rw,rh,cv2,np,torch):
        feats=torch.from_numpy(fs.transpose(0,3,1,2).copy()).float().to('cuda')/127.5-1
        mt=torch.from_numpy(ms[:,None].copy()).float().to('cuda')
        n=len(frames); comps=[None]*n
        with torch.inference_mode():
            enc=model.encoder(feats*(1-mt)); enc=enc.view(1,n,*enc.shape[1:])
            for center in range(0,n,5):
                near=list(range(max(0,center-5),min(n,center+6)))
                refs=[i for i in range(0,n,10) if i not in near]
                pred=model.infer(enc[0,near+refs],mt[near+refs])
                pred=((torch.tanh(model.decoder(pred[:len(near)]))+1)*127.5).clamp(0,255).byte().cpu().permute(0,2,3,1).numpy()
                for i,idx in enumerate(near): comps[idx]=pred[i].astype('float32') if comps[idx] is None else (comps[idx]+pred[i])*0.5
        results=[]
        for frame,comp in zip(frames,comps):
            result=frame.copy(); result[y0:y0+rh,x0:x0+rw]=cv2.resize(comp,(rw,rh)).astype('uint8'); results.append(result)
        return results

if __name__=='__main__' and '--worker' in sys.argv:
    print(json.dumps(worker(json.load(sys.stdin)),ensure_ascii=False))
