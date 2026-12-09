"""Local official PP-OCRv5 detector/recognizer, pinned weights, CPU only."""
from runtime_paths import path as runtime_path
import hashlib,json,subprocess,sys,threading,queue,tempfile,contextlib
from pathlib import Path
ROOT=Path(str(runtime_path('paddle_ocr')))
PYTHON=Path(str(runtime_path('workspace') / 'WechatVideo/_kit/runtime/python/python.exe'))

def _verify_weights():
    manifest=json.loads((ROOT/'模型来源.json').read_text(encoding='utf-8'))
    for name,model in manifest['models'].items():
        for filename,digest in model['files'].items():
            path=ROOT/'models'/name/filename
            if hashlib.sha256(path.read_bytes()).hexdigest()!=digest:raise ValueError('PaddleOCR 模型指纹不符：'+str(path))

_resident = None

class ResidentSession:
    """Opt-in OCR worker with one pinned-model load and bounded waits."""
    def __init__(self, startup_timeout=120, request_timeout=600):
        self.startup_timeout=startup_timeout
        self.request_timeout=request_timeout
        self.process=None
        self.responses=queue.Queue()
        self.lock=threading.Lock()
        self.stderr=None

    def _read_stdout(self):
        for line in self.process.stdout:
            self.responses.put(line)
        self.responses.put(None)

    def _response(self,timeout):
        try: line=self.responses.get(timeout=timeout)
        except queue.Empty as exc:
            self.close()
            raise TimeoutError('PaddleOCR 常驻进程超时') from exc
        if line is None:
            self.stderr.seek(0)
            raise ValueError('PaddleOCR 常驻进程退出：'+self.stderr.read()[-1000:])
        try: response=json.loads(line)
        except ValueError as exc:raise ValueError('PaddleOCR 常驻进程输出无效') from exc
        if response.get('error'):raise ValueError('PaddleOCR 执行失败：'+response['error'])
        return response

    def __enter__(self):
        global _resident
        if _resident is not None:raise RuntimeError('PaddleOCR 常驻进程已经启动')
        _verify_weights()
        self.stderr=tempfile.TemporaryFile(mode='w+',encoding='utf-8')
        self.process=subprocess.Popen([str(PYTHON),'-X','utf8',str(Path(__file__).resolve()),'--resident'],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=self.stderr,text=True,encoding='utf-8',
            bufsize=1,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        threading.Thread(target=self._read_stdout,daemon=True).start()
        try:
            if self._response(self.startup_timeout).get('status')!='ready':raise ValueError('PaddleOCR 启动响应无效')
        except BaseException:
            self.close()
            raise
        _resident=self
        return self

    def detect(self,paths):
        with self.lock:
            if not self.process or self.process.poll() is not None:raise ValueError('PaddleOCR 常驻进程未运行')
            self.process.stdin.write(json.dumps([str(Path(x).resolve()) for x in paths],ensure_ascii=False)+'\n')
            self.process.stdin.flush()
            result=self._response(self.request_timeout).get('result')
            if not isinstance(result,list) or len(result)!=len(paths):raise ValueError('PaddleOCR 结果帧数不符')
            return result

    def close(self):
        global _resident
        if _resident is self:_resident=None
        if self.process:
            if self.process.poll() is None:
                try:
                    self.process.stdin.close()
                    self.process.wait(timeout=5)
                except (OSError,subprocess.TimeoutExpired):
                    self.process.kill()
                    self.process.wait(timeout=5)
            if self.process.stdout:self.process.stdout.close()
            self.process=None
        if self.stderr:self.stderr.close();self.stderr=None

    def __exit__(self,exc_type,exc,tb):
        self.close()

def resident_session(*, startup_timeout=120, request_timeout=600):
    return ResidentSession(startup_timeout,request_timeout)

def detect_frames(paths):
    """Returns one dict per image with located text and detector polygons."""
    if _resident is not None:return _resident.detect(paths)
    _verify_weights()
    p=subprocess.run([str(PYTHON),'-X','utf8',str(Path(__file__).resolve()),'--worker'],input=json.dumps([str(Path(x).resolve()) for x in paths],ensure_ascii=False),encoding='utf-8',capture_output=True,timeout=600,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if p.returncode:raise ValueError('PaddleOCR 执行失败：'+p.stderr[-1000:])
    try: return json.loads(p.stdout.splitlines()[-1])
    except (ValueError,IndexError) as exc:raise ValueError('PaddleOCR 输出格式无效') from exc

def numeric_track(rows, times):
    """Locate a repeated changing numeric display; never sufficient to approve alone."""
    import re, math
    if len(rows)!=len(times) or len(rows)<3:return None
    groups={}
    for i,row in enumerate(rows):
        for line in row['lines']:
            digits=re.sub(r'\D','',line['text'])
            if line['score']<.5 or len(digits)<3 or any('\u4e00'<=c<='\u9fff' for c in line['text']):continue
            key=(len(digits),digits[:2]);groups.setdefault(key,{}).setdefault(i,line)
    candidates=sorted((v for v in groups.values() if len(v)>=3),key=len,reverse=True)
    if not candidates or (len(candidates)>1 and len(candidates[0])<2*len(candidates[1])):return None
    track=dict(candidates[0]);weak_indices=[]
    for i,row in enumerate(rows):
        if i in track:continue
        if i-1 not in track or i+1 not in track:return None
        plausible=[]
        for line in row['lines']:
            digits=re.sub(r'\D','',line['text'])
            if line['score']>=.3 and len(digits)>=3 and not any('\u4e00'<=c<='\u9fff' for c in line['text']):plausible.append(line)
        if len(plausible)!=1:return None
        line=plausible[0];x,y,w,h=line['box'];a=track[i-1]['box'];b=track[i+1]['box']
        cx=((a[0]+a[2]/2)+(b[0]+b[2]/2))/2;cy=((a[1]+a[3]/2)+(b[1]+b[3]/2))/2
        if math.hypot((x+w/2-cx)/row['width'],(y+h/2-cy)/row['height'])>.06:return None
        track[i]=line;weak_indices.append(i)
    points=[]
    for i,line in sorted(track.items()):
        x,y,w,h=line['box'];points.append({'frame':i,'seconds':times[i],'text':line['text'],'box':line['box'],'weak':i in weak_indices,'x':(x+w/2)/rows[i]['width'],'y':(y+h/2)/rows[i]['height']})
    spread=max(math.hypot(a['x']-b['x'],a['y']-b['y']) for a in points for b in points)
    if spread<.04:return None
    # All other significant detections must be spatially near the numeric display.
    extra=[]; unknown=[]; seen=set()
    for i,line in track.items():
        x,y,w,h=line['box']; center=(x+w/2,y+h/2)
        for other in rows[i]['lines']:
            if other is line or (other['score']<.5 and (other['box'][2]<20 or other['box'][3]<20)):continue
            ox,oy,ow,oh=other['box'];dist=math.hypot(ox+ow/2-center[0],oy+oh/2-center[1])
            if dist>max(200,2.5*max(w,h)):return None
            if other['score']<.5 and other['box'][2]>=20 and other['box'][3]>=20:
                unknown.append({'frame':i,'width':rows[i]['width'],'height':rows[i]['height'],'box':other['box'],'text':other['text'],'score':other['score']})
            if other['score']>=.5:
                text=other['text'].strip()
                if text and text not in seen:
                    extra.append({'frame':i,'seconds':times[i],'text':text,'box':other['box']});seen.add(text)
    for i,row in enumerate(rows):
        for box in row.get('detected_boxes',[]):
            x,y,w,h=box
            if w<20 or h<20:continue
            if any(x<q[0]+q[2] and q[0]<x+w and y<q[1]+q[3] and q[1]<y+h for q in [line['box'] for line in row['lines']]):continue
            unknown.append({'frame':i,'width':row['width'],'height':row['height'],'box':box,'text':'','score':0.0})
    if len(extra)>6 or len(unknown)>32:return None
    return {'points':points,'weak_points':[p for p in points if p['weak']],'extra_text':extra,'unknown_regions':unknown,'normalized_max_displacement':round(spread,4),'status':'requires_visual_confirmation'}

def create_worker():
    import os
    sys.path.insert(0,str(ROOT/'packages'));os.environ['PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK']='True'
    with contextlib.redirect_stdout(sys.stderr):
        from paddleocr import PaddleOCR
        base=ROOT/'models'
        return PaddleOCR(text_detection_model_name='PP-OCRv5_mobile_det',text_detection_model_dir=str(base/'PP-OCRv5_mobile_det'),text_recognition_model_name='PP-OCRv5_mobile_rec',text_recognition_model_dir=str(base/'PP-OCRv5_mobile_rec'),use_doc_orientation_classify=False,use_doc_unwarping=False,use_textline_orientation=False,device='cpu',cpu_threads=4,enable_mkldnn=False)

def worker(paths, ocr=None):
    if ocr is None:ocr=create_worker()
    with contextlib.redirect_stdout(sys.stderr):
        from PIL import Image
        import numpy as np
        output=[]
        for path in paths:
            image=np.asarray(Image.open(path).convert('RGB'))[:,:,::-1].copy()
            res=next(iter(ocr.predict(image))).json['res']; lines=[]
            for text,score,box in zip(res['rec_texts'],res['rec_scores'],res['rec_boxes']):
                x0,y0,x1,y1=map(int,box);lines.append({'text':str(text),'score':round(float(score),4),'box':[x0,y0,x1-x0,y1-y0]})
            boxes=[]
            for poly in res['dt_polys']:
                points=[list(map(int,p)) for p in poly];xs=[p[0] for p in points];ys=[p[1] for p in points]
                boxes.append([min(xs),min(ys),max(xs)-min(xs),max(ys)-min(ys)])
            output.append({'width':int(image.shape[1]),'height':int(image.shape[0]),'lines':lines,'detected_boxes':boxes})
    return output
if __name__=='__main__' and '--worker' in sys.argv:
    print(json.dumps(worker(json.load(sys.stdin)),ensure_ascii=False))
elif __name__=='__main__' and '--resident' in sys.argv:
    try:
        model=create_worker()
        print(json.dumps({'status':'ready'}),flush=True)
        for line in sys.stdin:
            try: response={'result':worker(json.loads(line),model)}
            except Exception as exc:response={'error':type(exc).__name__+': '+str(exc)}
            print(json.dumps(response,ensure_ascii=False),flush=True)
    except Exception as exc:
        print(json.dumps({'error':type(exc).__name__+': '+str(exc)},ensure_ascii=False),flush=True)
