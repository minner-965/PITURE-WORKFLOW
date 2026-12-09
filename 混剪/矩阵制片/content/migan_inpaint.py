"""MI-GAN masked frame repair, executed with the existing Python 3.12 runtime.

Upstream: Picsart-AI-Research/MI-GAN, MIT code and MIT weights; exact revision,
weights digest and license notices live in 矩阵制片/第三方/MI-GAN/来源.json.
This primitive does not decide whether any region is safe to erase.
"""
from runtime_paths import path as runtime_path
import hashlib,json,subprocess,sys
from pathlib import Path
ROOT=Path(str(runtime_path('workspace')))
MODEL=ROOT/'矩阵制片/第三方/MI-GAN/migan_pipeline_v2.onnx'
EXPECTED='6f1f3530a1a2324b19752018ce756088b07973cda8d7d890034ace5c8a48c40b'
PYTHON=ROOT/'WechatVideo/_kit/runtime/python/python.exe'

def run(jobs):
    """Each job has input, output, boxes [x,y,w,h]; returns mask metrics."""
    if hashlib.sha256(MODEL.read_bytes()).hexdigest()!=EXPECTED: raise ValueError('MI-GAN 模型指纹不符')
    proc=subprocess.run([str(PYTHON),'-X','utf8',str(Path(__file__).resolve()),'--worker'],input=json.dumps(jobs,ensure_ascii=False),encoding='utf-8',capture_output=True,timeout=900,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if proc.returncode:raise ValueError('MI-GAN 执行失败：'+proc.stderr[-800:])
    return json.loads(proc.stdout)

def worker(jobs):
    sys.path.insert(0,str(ROOT/'万物荟/WWHP/history/chatterbox/work/pylib'))
    import numpy as np
    import onnxruntime as ort
    from PIL import Image
    session=ort.InferenceSession(str(MODEL),providers=['CPUExecutionProvider'])
    output=[]
    for job in jobs:
        im=np.asarray(Image.open(job['input']).convert('RGB'));h,w=im.shape[:2];mask=np.full((h,w),255,dtype=np.uint8)
        for x,y,bw,bh in job['boxes']:
            # Expand OCR boxes to include outlines and antialiasing.
            x0=max(0,int(x)-24);y0=max(0,int(y)-64);x1=min(w,int(x+bw)+24);y1=min(h,int(y+bh)+96)
            if x0>=x1 or y0>=y1:raise ValueError('掩膜坐标无效')
            mask[y0:y1,x0:x1]=0
        fraction=float((mask==0).mean())
        if fraction==0 or fraction>.20: raise ValueError('掩膜为空或覆盖超过画面20%')
        result=session.run(None,{'image':im.transpose(2,0,1)[None],'mask':mask[None,None]})[0][0].transpose(1,2,0)
        # Composite exactly to prevent modifications outside the mask.
        result=np.where(mask[:,:,None]==0,result,im).astype('uint8')
        Image.fromarray(result).save(job['output'])
        output.append({'input':job['input'],'output':job['output'],'masked_fraction':fraction,'outside_unchanged':bool(np.array_equal(result[mask!=0],im[mask!=0]))})
    return output
if __name__=='__main__' and '--worker' in sys.argv:
    print(json.dumps(worker(json.load(sys.stdin)),ensure_ascii=False))
