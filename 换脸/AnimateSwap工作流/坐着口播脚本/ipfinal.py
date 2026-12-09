# ipfinal.py join | build A|B : join lip-synced shots to a 1080x1920 master; A = no inserts, B = with inserts; then titles/captions/music by the MixCut engine
import sys,json,subprocess,os,shutil; from pathlib import Path
H=Path(__file__).parent; N=Path('F:/codex/AnimateSwap工作流/素材/工厂IP_坐着口播'); W=Path('F:/codex/AnimateSwap工作流'); O=Path('D:/AnimateSwap/ComfyUI/ComfyUI/output/AnimateSwap')
FF='F:/codex/WHFactory/project/work/mixcut-windows-main/publish/bin/ffmpeg.exe'; PY=sys.executable; sys.path.insert(0,str(H)); import ipswap as s; P=list(s.P.values()); TOT=P[-1]['f1']
NAR=N/'配音_对齐画面.wav'; TXT=N/'配音文案.txt'; V=['-c:v','libx264','-preset','slow','-crf','10','-pix_fmt','yuv420p','-color_range','tv','-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709']
TITLE,DROP=118,264
def lip(t): return [f for f in sorted(O.glob(f'{s.TAG}口型_{t}_0*.mp4')) if 'audio' in f.name][-1]
def run(*a): subprocess.run([str(x) for x in a],check=True)
def join():
    # while the title panel is on (first TITLE frames) the opening shot sits DROP px lower, the filled-in strip is behind the panel
    run(FF,'-v','error','-y','-i',H/'s1/dub.wav','-af',f'apad,atrim=0:{TOT/25}',NAR); i=[];f='';o=[]
    for k,p in enumerate(P):
        i+=['-i',Path('D:/AnimateSwap/ComfyUI/ComfyUI/input')/f"ipbg{s.MP}_{p['name']}.mp4"]; n=p['f1']-p['f0']; z=f"tpad=stop_mode=clone:stop=6,trim=end_frame={n},setpts=N/25/TB,scale=1088:1920:flags=lanczos:out_color_matrix=bt709:out_range=tv,crop=1080:1920,setsar=1,format=yuv420p"
        if k==0: f+=f"[0:v]{z},split[a][b];[a]trim=end_frame={TITLE},setpts=N/25/TB,pad=1080:{1920+DROP}:0:{DROP},crop=1080:1920:0:0,fillborders=top={DROP}:mode=smear[a1];[b]trim=start_frame={TITLE},setpts=N/25/TB[b1];"; o+=['[a1]','[b1]']
        else: f+=f"[{k}:v]{z}[v{k}];"; o.append(f'[v{k}]')
    run(FF,'-v','error','-y',*i,'-i',NAR,'-filter_complex',f+''.join(o)+f'concat=n={len(o)}[v]','-map','[v]','-map',f'{len(P)}:a','-r','25',*V,'-c:a','aac','-b:a','192k',N/'对口型_干净版.mp4')
def inserts():
    sys.path.insert(0,str(N/'插入画面')); import make_inserts as m; i=[];f='';last='[0:v]'
    for k,(q,(a,b)) in enumerate(m.T.items(),1):
        x,y=round(a*25),round(b*25); i+=['-i',N/f'插入画面/{q}.mp4']; f+=f"[{k}:v]trim=end_frame={y-x},setpts=(N+{x})/25/TB,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[q{k}];{last}[q{k}]overlay=eof_action=pass:enable='between(n,{x},{y-1})'[o{k}];"; last=f'[o{k}]'
    run(FF,'-v','error','-y','-i',N/'对口型_干净版.mp4',*i,'-filter_complex',f.rstrip(';'),'-map',last,'-map','0:a','-r','25','-frames:v',TOT,*V,'-c:a','copy',N/'对口型_加插入画面.mp4')
def build(v):
    src=N/('对口型_加插入画面.mp4' if v=='B' else '对口型_干净版.mp4'); out=N/('成片_杨平_播放高能跟着做吗_有插入画面.mp4' if v=='B' else '成片_杨平_播放高能跟着做吗_无插入画面.mp4'); req=N/f'factory_request_{v}.json'
    one=H/'s1/script.txt'; one.write_text(''.join(TXT.read_text('utf-8-sig').split()),'utf8')
    bgm=sys.argv[3:4]; a=[PY,'-X','utf8',W/'make_factory_request.py','--video',src,'--narration',NAR,'--script',one,'--chars',H/'s1/chars.srt','--title-lines','视频播放高的产品','能跟着做吗','--focus','跟着做','--out',out,'--request',req]
    run(*a,*(['--bgm',bgm[0]] if bgm else []))
    for x in (out,out.with_suffix('.srt')): x.unlink(missing_ok=True)
    r=subprocess.run(['pwsh','-NoProfile','-Command',f"[Console]::OutputEncoding=[Text.Encoding]::UTF8; Set-Location 'F:/codex/WHFactory/project'; & './执行工厂混剪.cmd' --python work/wanwuhui_1125/mixcut_adapter.py --request '{req}'; exit $LASTEXITCODE"],cwd='F:/codex/WHFactory/project',capture_output=True); t=r.stdout.decode('utf8','replace'); print(t[-1500:],r.stderr.decode('utf8','replace')[-1500:]); r.check_returncode()
    man=json.loads([l for l in t.splitlines() if l.strip().startswith('{')][-1])['manifest']; print(man); tmp=H/f's1/low_{v}.mp4'
    run(PY,'-X','utf8',W/'lower_music.py','--film',out,'--delivery',man,'--out',tmp); shutil.copy(tmp,out); print('DONE',out)
if __name__=='__main__': {'join':join,'ins':inserts,'build':lambda:build(sys.argv[2])}[sys.argv[1]]()
