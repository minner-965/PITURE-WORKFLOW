import sys,json,time,subprocess,urllib.request,urllib.error,traceback,shutil
from pathlib import Path
S=Path(__file__).parent; sys.path[:0]=[str(S),'F:/codex/矩阵制片/content']
from gpu_slot import gpu_slot
import seg
FF='F:/codex/WHFactory/project/work/mixcut-windows-main/publish/bin/ffmpeg.exe'
U='http://127.0.0.1:8189'; C=Path('D:/AnimateSwap/ComfyUI'); I=C/'ComfyUI/input'
LOG=open(S/'swapseg.log','a',encoding='utf8',buffering=1)
def log(*a): print(time.strftime('%H:%M:%S'),*a,file=LOG)
def up():
    try: urllib.request.urlopen(U+'/queue',timeout=3); return True
    except Exception: return False
def start():
    if up(): return
    lf=open('D:/AnimateSwap/logs/comfy_20261203c.log','ab')
    subprocess.Popen([str(C/'python_embeded/python.exe'),'-s','ComfyUI/main.py','--windows-standalone-build','--listen','127.0.0.1','--port','8189','--use-sage-attention','--reserve-vram','1','--disable-auto-launch'],cwd=C,stdout=lf,stderr=lf,stdin=subprocess.DEVNULL,creationflags=0x08000000)
    for _ in range(120):
        if up(): return
        time.sleep(2)
def run(name,g):
    r=urllib.request.Request(U+'/prompt',json.dumps({'prompt':g}).encode(),{'Content-Type':'application/json'})
    try: i=json.loads(urllib.request.urlopen(r).read())['prompt_id']
    except urllib.error.HTTPError as e: log(name,'REJECTED',e.read().decode()[:1500]); return
    log(name,'start',i); bad=0
    while True:
        time.sleep(5)
        try: h=json.load(urllib.request.urlopen(U+'/history/'+i,timeout=30)); bad=0
        except Exception:
            bad+=1
            if bad>30: log(name,'server lost'); return
            continue
        if i in h:
            s=h[i]['status'];t={m[0]:m[1]['timestamp'] for m in s['messages']}
            o=[f['filename'] for o in h[i]['outputs'].values() for f in o.get('gifs',[])+o.get('images',[]) if f.get('type')=='output']
            log(name,s['status_str'],round((max(t.values())-t['execution_start'])/60000,1),'min',o,[m[1].get('exception_message') for m in s['messages'] if m[0]=='execution_error']); return o
def free(): urllib.request.urlopen(urllib.request.Request(U+'/free',b'{"unload_models":true,"free_memory":true}',{'Content-Type':'application/json'}))
BK=Path('F:/codex/AnimateSwap工作流/备份/20261202-跨境保健品新规-已通过')
def cut(tag,src,sc):
    a,b,x,y=sc[:4]; n=seg.frames(x,y); out=I/f'seg_{tag}.mp4'
    k=(y-x)/(b-a)
    subprocess.run([FF,'-v','error','-y','-ss',str(a),'-t',str(b-a-.01),'-i',str(src),'-f','lavfi','-i','anullsrc=r=44100:cl=mono','-filter_complex',
      f'[0:v]setpts=(PTS-STARTPTS)*{k},fps=16,scale=480:848:force_original_aspect_ratio=increase:flags=lanczos,crop=480:848,setsar=1,tpad=stop_mode=clone:stop=40[v]','-map','[v]','-map','1:a','-frames:v',str(n),'-t',str(n/16),'-c:v','libx264','-crf','10','-pix_fmt','yuv420p','-c:a','aac',str(out)],check=True)
    return out.name,n
def graph(tag,clip,n,sc,ref,base):
    g=json.loads(json.dumps(base))
    for k in ('47','54','61','68','17','18','19','22','20','21'): g.pop(k,None)
    last=['13',0]
    for j,(x,y,w,h) in enumerate(sc[4]):
        g[f'9{j}0']={'class_type':'SolidMask','inputs':{'value':1.0,'width':w,'height':h}}
        g[f'9{j}1']={'class_type':'MaskComposite','inputs':{'x':x,'y':y,'operation':'add','destination':last,'source':[f'9{j}0',0]}}; last=[f'9{j}1',0]
    g['14']['inputs']['masks']=last
    g['2']['inputs'].update(video=clip,frame_load_cap=n); g['5']['inputs']['image']=ref
    g['36']['inputs']['length']=n; g['31']['inputs']['text']=sc[5]+seg.TAIL
    g['40']['inputs']['filename_prefix']=f'AnimateSwap/分镜_{tag}'
    return g
if __name__=='__main__':
    try:
        shutil.copy(S/'h/f_7.png',I/seg.F_REF)
        base=json.loads((BK/'换人_接口提交.json').read_text('utf8')); jobs=[]
        for p,src,L,ref in (('F','full.mp4',seg.F,seg.F_REF),('G','gest.mp4',seg.G,seg.A_REF)):
            for i,sc in enumerate(L,1):
                c,n=cut(f'{p}{i}',S/src,sc); jobs.append((f'{p}{i}',graph(f'{p}{i}',c,n,sc,ref,base)))
        jobs.append(('F1_half',graph('F1_half','seg_F1.mp4',seg.frames(*seg.F[0][2:4]),seg.F[0],seg.A_REF,base)))
        want=sys.argv[1:]; jobs=[j for j in jobs if not want or j[0] in want]
        log('waiting',[j[0] for j in jobs])
        with gpu_slot('comfyui_swap-分镜换人'):
            log('slot acquired'); start()
            for n,g in jobs: run(n,g)
            free()
        log('ALL DONE')
    except BaseException: log(traceback.format_exc()); log('ALL DONE (failed)')
