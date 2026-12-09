# builds and renders the insert shots (HyperFrames 0.9.86, Apache-2.0): 1080x1920, 25 fps. Title panel sits above y=600, captions at about y=1500: keep both areas empty.
import os,subprocess,shutil,sys,json
from pathlib import Path
D=Path(__file__).resolve().parent; W=Path('F:/codex/WechatVideo/work'); FF='F:/codex/WHFactory/project/work/mixcut-windows-main/publish/bin/ffmpeg.exe'
H='E:/共享文件夹/素材库/万物荟工厂/'
T=dict(a=(5.80,8.72),b=(12.84,16.26),c=(19.29,22.25),e=(25.30,27.60),d=(29.70,31.67))      # insert times in the dub, seconds (a, b cover the shot seams at 5.96 and 13.04)
SRC=dict(b=(H+'横屏剪辑素材/26.12.3/47df92c87c05d1d126346f89bbe451ec_raw.mp4',1.0,'crop=ih*4/3:ih:iw*0.06:0','瓶上写的含量 谁来核'),
         e=(H+'横屏剪辑素材/26.10.30/2026-10-09 135248_20261030_172142.mp4',4.0,'crop=ih*4/3:ih:(iw-ih*4/3)/2:0','香港万物荟保健食品工厂'),
         d=(H+'横屏剪辑素材/26.10.30/2026-10-08 164422.mp4',0.2,'crop=ih*4/3:ih:(iw-ih*4/3)/2:0','称料'))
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
        body='''<style>.r{position:absolute;left:0;width:1080px;text-align:center;font-family:S}</style><div class="r" id="x" style="top:720px;font-size:140px;line-height:170px">瓶上写的</div>
<div class="r" id="ne" style="top:910px;font-size:150px;line-height:160px;color:#e8b04a;font-family:Y">≠</div><div class="r" id="z" style="top:1090px;font-size:140px;line-height:170px;color:#a9dc83">瓶里装的</div>'''
        js='tl.fromTo("#x",{opacity:0,y:30},{opacity:1,y:0,duration:.25,ease:"power2.out"},0);tl.fromTo("#ne",{opacity:0,scale:.4},{opacity:1,scale:1,duration:.25,ease:"back.out(2)"},.6);tl.fromTo("#z",{opacity:0,y:30},{opacity:1,y:0,duration:.25,ease:"power2.out"},1.0)'
    else:
        body='''<style>.q{position:absolute;left:81px;width:918px;height:250px;border:4px solid #8fc26b;border-radius:28px;background:#1f4436;padding:0 48px;display:flex;align-items:center;font:84px S}.q b{font:60px Y;color:#17352a;background:#a9dc83;border-radius:50%;width:96px;height:96px;line-height:96px;text-align:center;margin-right:40px;flex:none}
.eg{position:absolute;top:616px;left:0;width:1080px;text-align:center;font:58px S;line-height:70px}</style>
<div class="eg" id="eg">多问一句</div><div class="q" id="q1" style="top:760px"><b>1</b>含量由谁来核</div><div class="q" id="q2" style="top:1080px"><b>2</b>凭哪张证书</div>'''
        js=f'tl.fromTo("#eg",{{opacity:0}},{{opacity:1,duration:.2}},0);tl.fromTo("#q1",{{opacity:0,y:40}},{{opacity:1,y:0,duration:.3,ease:"power2.out"}},{C[0]});tl.fromTo("#q2",{{opacity:0,y:40}},{{opacity:1,y:0,duration:.3,ease:"power2.out"}},{C[1]})'
    (p/'index.html').write_text(page(k,body,js,d),encoding='utf8'); (p/'meta.json').write_text(json.dumps({'id':k,'name':k}),encoding='utf8'); shutil.copy(W/'hyperframes-smoke-test/hyperframes.json',p)
def render(k):
    t=W/'hyperframes-tools'; e=dict(os.environ,HYPERFRAMES_FFMPEG_PATH=str(t/'ffmpeg/bin/ffmpeg.exe'),HYPERFRAMES_FFPROBE_PATH=str(t/'ffmpeg/bin/ffprobe.exe'),HYPERFRAMES_NO_TELEMETRY='1',HYPERFRAMES_BROWSER_PATH='F:/codex/WechatVideo/_kit/apps/Chrome/chrome.exe' if Path('F:/codex/WechatVideo/_kit/apps/Chrome/chrome.exe').exists() else 'C:/Program Files/Google/Chrome/Application/chrome.exe')
    e['PATH']='F:\\codex\\WechatVideo\\_kit\\runtime\\node\\bin;'+e['PATH']; out=D/f'{k}.mp4'; out.unlink(missing_ok=True)
    subprocess.run(['node',str(t/'runtime/node_modules/hyperframes/bin/hyperframes.mjs'),'render',str(D/k),'--quality','delivery','--fps','25','--sdr','--workers','2','-o',str(out)],check=True,env=e,cwd=D); print(k,frames(k),'frames wanted')
C=(0.55,1.55)   # card c: question 1 and 2 appear with the words (多问一句 19.29, 含量由谁来核 ~19.8, 凭哪张证书 ~20.9)
def record():
    """per-shot footageFrame record required for factory footage (rect/titleRect in the 1080x1920 frame)"""
    r=[]
    for k,(a,b) in T.items():
        x={'id':k,'start':a,'end':b,'engine':'HyperFrames 0.9.86 (Apache-2.0, github.com/heygen-com/hyperframes)'}
        if k in SRC: f,ss,crop,lab=SRC[k]; x['footageFrame']={'rect':[81,716,918,689],'titleRect':[0,612,1080,80],'title':lab,'fit':'cover (ffmpeg '+crop+', no stretch)','borderPx':4,'cornerRadiusPx':28,'source':f,'sourceStart':ss}
        else: x['card']={'a':'瓶上写的≠瓶里装的','c':'多问一句：1 含量由谁来核 2 凭哪张证书'}[k]
        r.append(x)
    (D/'插入画面记录.json').write_text(json.dumps(r,ensure_ascii=False,indent=1),encoding='utf8')

if __name__=='__main__':
    for k in sys.argv[1:] or list(T): build(k); render(k)
    record()
