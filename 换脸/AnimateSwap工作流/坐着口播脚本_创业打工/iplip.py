# iplip.py NAME... : InfiniteTalk per seated shot (25 fps, audio slice of the dub), then iplip.py join
import sys,json,subprocess,glob,traceback; from pathlib import Path
H=Path(__file__).parent; sys.path.insert(0,str(H)); import swapseg as w,ipswap as s; from gpu_slot import gpu_slot
O=w.C/'ComfyUI/output/AnimateSwap'; P=s.P
base=json.loads((w.BK/'对口型_接口提交.json').read_text('utf8')); [base.pop(k,None) for k in ('131','299','293')]
PR='一位中国男士坐在办公桌前对着镜头讲话，口型清晰，表情自然，眼神有交流，轻微的头部动作和手势，真实摄影'
def swapfile(t): return [f for f in sorted(O.glob(f'{s.TAG}_{t}_0*.mp4')) if 'audio' not in f.name][-1]
def prep(t):
    p=P[t]; n=p['f1']-p['f0']; n=max(n+1,81); d=n/25; a=w.I/f'iplip{s.MP}_{t}.wav'; v=w.I/f'iplipv{s.MP}_{t}.mp4'
    subprocess.run([w.FF,'-v','error','-y','-i',str(H/'s1/dub.wav'),'-af',f'apad,atrim={p["f0"]/25}:{p["f0"]/25+(p["f1"]-p["f0"])/25},asetpts=PTS-STARTPTS,apad,atrim=0:{d}','-ar','44100',str(a)],check=True)
    subprocess.run([w.FF,'-v','error','-y','-i',(str(swapfile(t)) if s.MP else str(w.I/f'ipfix_{t}.mp4')),'-i',str(a),'-vf','tpad=stop_mode=clone:stop=80','-map','0:v','-map','1:a','-t',str(d+1),'-c:v','libx264','-crf','8','-pix_fmt','yuv420p','-c:a','aac',str(v)],check=True)
    g=json.loads(json.dumps(base)); g['125']['inputs']['audio']=a.name; g['228']['inputs']['video']=v.name; g['308']['inputs']['text']=PR; g['311']['inputs'].update(filename_prefix=f'AnimateSwap/{s.TAG}口型_{t}',crf=10); return g
if __name__=='__main__':
    try:
        with gpu_slot('comfyui_swap-坐着口播对口型'):
            w.start()
            for t in sys.argv[1:]: w.run('iplip_'+t,prep(t))
            w.free()
        w.log('IPLIP DONE')
    except BaseException: w.log(traceback.format_exc()); w.log('IPLIP DONE failed')
