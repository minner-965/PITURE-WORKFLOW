# lip.py TAG=swapfile ... : per-scene lip sync (audio slice, clone-padded video, min 85 frames)
import sys,json,traceback,subprocess; from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent)); import swapseg as w,seg; from gpu_slot import gpu_slot
O=Path('D:/AnimateSwap/ComfyUI/ComfyUI/output/AnimateSwap'); M=Path('F:/codex/AnimateSwap工作流/素材')
DUB={'G':M/'化妆品流程_手势/杨平配音.wav','F':M/'出口代工_全身/杨平配音.wav'}
base=json.loads((w.BK/'对口型_接口提交.json').read_text('utf8')); base.pop('131',None); base.pop('299',None); base.pop('293',None)
PR='一位中国男士站着对着镜头讲话，口型清晰，表情自然，眼神有交流，轻微的头部动作和手势，真实摄影'
def prep(t,f):
    x,y=(seg.F if t[0]=='F' else seg.G)[int(t[1])-1][2:4]; n=max(round((y-x)*25)+1,81); d=n/25
    subprocess.run([w.FF,'-v','error','-y','-ss',str(x),'-t',str(y-x),'-i',str(DUB[t[0]]),'-af',f'apad,atrim=0:{d}','-ar','44100',str(w.I/f'lip_{t}.wav')],check=True)
    subprocess.run([w.FF,'-v','error','-y','-i',str(O/f if (O/f).exists() else w.I/f),'-i',str(w.I/f'lip_{t}.wav'),'-vf','tpad=stop_mode=clone:stop=80','-map','0:v','-map','1:a','-t',str(d+1),'-c:v','libx264','-crf','8','-pix_fmt','yuv420p','-c:a','aac',str(w.I/f'lipv_{t}.mp4')],check=True)
    g=json.loads(json.dumps(base)); g['125']['inputs']['audio']=f'lip_{t}.wav'; g['228']['inputs']['video']=f'lipv_{t}.mp4'; g['308']['inputs']['text']=PR; g['311']['inputs']['filename_prefix']=f'AnimateSwap/分镜口型_{t}'; return g
if __name__=='__main__':
    try:
        a=[x.split('=') for x in sys.argv[1:]]; J=[(t,prep(t,f)) for t,f in a]
        with gpu_slot('comfyui_swap-分镜对口型'):
            w.start()
            for t,g in J: w.run('lip_'+t,g)
            w.free()
        w.log('LIP DONE')
    except BaseException: w.log(traceback.format_exc()); w.log('LIP DONE failed')
