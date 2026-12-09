# builds and renders the insert shots (HyperFrames 0.9.86, Apache-2.0): 1080x1920, 25 fps. Title panel sits above y=600, captions at about y=1500: keep both areas empty.
import os,subprocess,shutil,sys,json
from pathlib import Path
D=Path(__file__).resolve().parent; W=Path('F:/codex/WechatVideo/work'); FF='F:/codex/WHFactory/project/work/mixcut-windows-main/publish/bin/ffmpeg.exe'
H='E:/共享文件夹/素材库/万物荟工厂/'
T=dict(a=(6.00,8.12),b=(10.16,12.56),c=(15.92,21.28),d=(23.32,25.64),e=(29.60,32.56))      # insert times in the dub, seconds
SRC=dict(b=(H+'工厂竖屏素材/26.10.30/硬胶囊制作3.mp4',.3,'crop=iw:iw*3/4:0:ih*0.14','一批货做出来了'),
         d=(H+'横屏剪辑素材/26.10.30/2026-10-08 164932.mp4',7.2,'crop=ih*4/3:ih:iw*0.02:0','称料 定配方'),
         e=(H+'横屏剪辑素材/26.10.30/2026-10-08 170546_20261030_172050.mp4',25.6,'crop=ih*4/3:ih:iw*0.06:0','香港万物荟保健食品工厂'))
CSS='''@font-face{font-family:S;src:url(assets/serif.ttf)}@font-face{font-family:Y;src:url(assets/yahei.ttc)}
*{margin:0;padding:0;box-sizing:border-box}html,body{width:1080px;height:1920px;overflow:hidden;background:#17352a}
#root{position:relative;width:1080px;height:1920px;background:#17352a;font-family:Y;color:#f6f3e8}
.lab{position:absolute;left:0;width:1080px;top:612px;text-align:center;font:64px S;line-height:80px}
.fr{position:absolute;left:81px;top:716px;width:918px;height:689px;border-radius:28px;border:4px solid #8fc26b;overflow:hidden}.fr video{width:100%;height:100%;object-fit:cover;display:block}'''
def page(k,body,js,dur): return f'''<!doctype html><html lang="zh"><head><meta charset="utf-8"><meta name="viewport" content="width=1080, height=1920"><script src="assets/gsap.min.js"></script><style>{CSS}</style></head><body>
<div id="root" data-composition-id="main" data-start="0" data-duration="{dur}" data-fps="25" data-width="1080" data-height="1920">{body}</div>
<script>window.__timelines=window.__timelines||{{}};const tl=gsap.timeline({{paused:true}});{js};window.__timelines["main"]=tl;</script></body></html>'''
def frames(k): a,b=T[k]; return round(b*25)-round(a*25)
def build(k):
    p=D/k; shutil.rmtree(p,ignore_errors=True); (p/'assets').mkdir(parents=True); n=frames(k); d=n/25
    shutil.copy(W/'account-series/2025-2026/inspection-001/film/assets/gsap.min.js',p/'assets'); shutil.copy('F:/codex/WHFactory/project/work/migration_factory/new-episode-font/NotoSerifSC-Black.ttf',p/'assets/serif.ttf'); shutil.copy('C:/Windows/Fonts/msyhbd.ttc',p/'assets/yahei.ttc')
    if k in SRC:
        f,ss,crop,lab=SRC[k]; subprocess.run([FF,'-v','error','-y','-ss',str(ss),'-i',f,'-t',str(d+.2),'-an','-vf',crop+',scale=1224:918:flags=lanczos,fps=25,setsar=1,format=yuv420p','-c:v','libx264','-crf','8','-g','5','-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709',str(p/'assets/v.mp4')],check=True)
        body=f'<div class="lab" id="lab">{lab}</div><div class="fr" id="fr"><video id="v" src="assets/v.mp4" data-start="0" data-duration="{d}" data-track-index="0" muted playsinline></video></div>'
        js='tl.fromTo("#lab",{opacity:0,y:20},{opacity:1,y:0,duration:.25,ease:"power2.out"},0);tl.fromTo("#fr",{scale:.97},{scale:1,duration:.3,ease:"power2.out"},0)'
    elif k=='a':
        body='''<style>.r{position:absolute;left:0;width:1080px;text-align:center;font-family:S}</style><div class="r" id="x" style="top:720px;font-size:150px;line-height:180px">播放高</div>
<div class="r" id="ne" style="top:920px;font-size:150px;line-height:160px;color:#e8b04a;font-family:Y">≠</div><div class="r" id="z" style="top:1100px;font-size:150px;line-height:180px;color:#a9dc83">有人买</div>'''
        js='tl.fromTo("#x",{opacity:0,y:30},{opacity:1,y:0,duration:.25,ease:"power2.out"},0);tl.fromTo("#ne",{opacity:0,scale:.4},{opacity:1,scale:1,duration:.25,ease:"back.out(2)"},.45);tl.fromTo("#z",{opacity:0,y:30},{opacity:1,y:0,duration:.25,ease:"power2.out"},.75)'
    else:
        col=lambda i,x,num,c,cs,foot:f'''<div class="col" id="c{i}" style="left:{x}px;border-color:{c}"><div class="num" style="color:{c}">{num}</div><div class="sub">播放</div><div class="ln"></div>'''+''.join(f'<div class="bub b{i}">{q}</div>' for q in cs)+f'<div class="ft" id="f{i}" style="background:{c}">{foot}</div></div>'
        body='''<style>.col{position:absolute;top:700px;width:448px;height:720px;border:4px solid;border-radius:28px;background:#1f4436;padding:30px 28px;text-align:center}.num{font:96px S;line-height:110px}.sub{font-size:38px;line-height:50px;color:#cfd9c9}
.ln{height:2px;background:#4a6e5d;margin:20px 0 24px}.bub{font-size:38px;line-height:56px;background:#f6f3e8;color:#1b2b24;border-radius:20px;padding:14px 10px;margin-bottom:20px}.ft{position:absolute;left:0;bottom:0;width:100%;height:88px;line-height:88px;font-size:42px;color:#17352a;border-radius:0 0 22px 22px}
.eg{position:absolute;top:616px;left:0;width:1080px;text-align:center;font:58px S;line-height:70px}.eg span{font:30px Y;border:2px solid #8fa99b;border-radius:10px;padding:4px 14px;margin-left:20px;vertical-align:middle;color:#cfd9c9}</style>
<div class="eg" id="eg">看评论在问什么<span>举例</span></div>'''+col(1,81,'30万','#e8b04a',['剧情太好笑了','演员是谁','等下一集'],'聊剧情')+col(2,551,'3000','#a9dc83',['哪里能买','多少钱一瓶','有链接吗'],'问购买')
        t1,t2,t3,t4=C
        js=f'tl.fromTo("#c1",{{opacity:0,y:40}},{{opacity:1,y:0,duration:.3,ease:"power2.out"}},0.02);tl.fromTo(".b1",{{opacity:0,x:-30}},{{opacity:1,x:0,duration:.22,stagger:.22}},{t1});tl.fromTo("#f1",{{opacity:0}},{{opacity:1,duration:.2}},{t2-.25});tl.fromTo("#c2",{{opacity:0,y:40}},{{opacity:1,y:0,duration:.3,ease:"power2.out"}},{t2});tl.fromTo(".b2",{{opacity:0,x:30}},{{opacity:1,x:0,duration:.22,stagger:.22}},{t3});tl.fromTo("#f2",{{opacity:0}},{{opacity:1,duration:.2}},{t4})'
    (p/'index.html').write_text(page(k,body,js,d),encoding='utf8'); (p/'meta.json').write_text(json.dumps({'id':k,'name':k}),encoding='utf8'); shutil.copy(W/'hyperframes-smoke-test/hyperframes.json',p)
def render(k):
    t=W/'hyperframes-tools'; e=dict(os.environ,HYPERFRAMES_FFMPEG_PATH=str(t/'ffmpeg/bin/ffmpeg.exe'),HYPERFRAMES_FFPROBE_PATH=str(t/'ffmpeg/bin/ffprobe.exe'),HYPERFRAMES_NO_TELEMETRY='1',HYPERFRAMES_BROWSER_PATH='F:/codex/WechatVideo/_kit/apps/Chrome/chrome.exe' if Path('F:/codex/WechatVideo/_kit/apps/Chrome/chrome.exe').exists() else 'C:/Program Files/Google/Chrome/Application/chrome.exe')
    e['PATH']='F:\\codex\\WechatVideo\\_kit\\runtime\\node\\bin;'+e['PATH']; out=D/f'{k}.mp4'; out.unlink(missing_ok=True)
    subprocess.run(['node',str(t/'runtime/node_modules/hyperframes/bin/hyperframes.mjs'),'render',str(D/k),'--quality','delivery','--fps','25','--sdr','--workers','2','-o',str(out)],check=True,env=e,cwd=D); print(k,frames(k),'frames wanted')
C=(1.3,2.72,3.98,4.75)   # card c: comments left, right column, comments right, footer right
if __name__=='__main__':
    for k in sys.argv[1:] or list(T): build(k); render(k)
    record()
def record():
    """per-shot footageFrame record required for factory footage (rect/titleRect in the 1080x1920 frame)"""
    r=[]
    for k,(a,b) in T.items():
        x={'id':k,'start':a,'end':b,'engine':'HyperFrames 0.9.86 (Apache-2.0, github.com/heygen-com/hyperframes)'}
        if k in SRC: f,ss,crop,lab=SRC[k]; x['footageFrame']={'rect':[81,716,918,689],'titleRect':[0,612,1080,80],'title':lab,'fit':'cover (ffmpeg '+crop+', no stretch)','borderPx':4,'cornerRadiusPx':28,'source':f,'sourceStart':ss}
        else: x['card']={'a':'播放高≠有人买','c':'30万播放评论聊剧情 / 3000播放评论问购买（举例）'}[k]
        r.append(x)
    (D/'插入画面记录.json').write_text(json.dumps(r,ensure_ascii=False,indent=1),encoding='utf8')
