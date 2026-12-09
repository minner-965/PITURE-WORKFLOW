from pathlib import Path
from html import escape
from urllib.parse import urlencode
from urllib.request import urlopen, Request
import re, json

root=Path('work/wx-redesign')
build=Path('work/revision-build')
media=root/'assets'
data=json.loads((root/'timing.json').read_text(encoding='utf-8'))
duration=data['duration']
css=(build/'film.css').read_text(encoding='utf-8-sig')
def rail(left,right,dark=False):
    theme=' light' if dark else ''
    return f'<header class="rail{theme}"><span class="section">{left}</span><span>{right}</span></header>'
def footer(text,index,dark=False):
    theme=' light' if dark else ''
    return f'<footer class="credits{theme}"><span>{text}</span><span class="folio">{index:02d} / 05</span></footer>'
def photobox(classes,file,desc,label=''):
    tag=f'<figcaption class="photo-tag">{label}</figcaption>' if label else ''
    return f'<figure class="photo-box {classes}"><img class="photo" src="assets/images/{file}.jpg" alt="{desc}">{tag}</figure>'
x={s['id']:s for s in data['scenes']}
body={}
js={}
body['cover']=rail('跨境保健品','原产地解读')+'''
<h1 class="center-title cover-title"><span>海外装瓶，</span><span class="clay">就算海外原产？</span></h1>
'''+photobox('cover-visual','bottle','琥珀色瓶装保健品与胶囊的示意图')+'''
<div class="cover-rule" aria-hidden="true"></div>
'''+footer('选题源自《跨境进口保健品半成品》',1)
js['cover']="""
tl.fromTo("#cover-page .photo",{scale:1.01,y:-4},{scale:1.071,y:7,duration:D,ease:"sine.inOut"},0);
tl.fromTo("#cover-page h1 span:last-child",{y:9},{y:0,duration:.65,ease:"power2.out"},0);
tl.fromTo("#cover-page .cover-rule",{scaleX:.05,transformOrigin:"center"},{scaleX:1,duration:1.0,ease:"power2.out"},.20);
"""
body['inbound']='''
<figure class="photo-box inbound-visual">
  <img class="photo" src="assets/images/warehouse.jpg" alt="保税物流仓储场景示意">
  <div class="image-shade"></div>
  <figcaption class="photo-tag">保税物流中心（B型）示意</figcaption>
</figure>
'''+rail('半成品进口','境内作业',True)+'''
<p class="inbound-label">半成品进境</p>
<div class="crossing">
  <div class="place"><strong>境外</strong><small>生产半成品</small></div>
  <div class="flow-arrow" aria-hidden="true"></div>
  <div class="place"><strong>境内</strong><small>进入保税物流中心</small></div>
</div>
<div class="tasks">
  <div class="task-row"><b>改换包装</b><span>流通性简单加工</span><i class="focus-rule"></i></div>
  <div class="task-row"><b>生产性灌装</b><span>另选合规场所</span><i class="focus-rule"></i></div>
</div>
'''+footer('依据《海关对保税物流中心（B型）的暂行管理办法》',2)
js['inbound']="""
tl.fromTo("#inbound-page .photo",{scale:1.09,x:-13},{scale:1.015,x:0,duration:D,ease:"sine.inOut"},0);
tl.fromTo("#inbound-page .flow-arrow",{scaleX:.06},{scaleX:1,duration:1.05,ease:"power2.inOut"},.08);
tl.fromTo("#inbound-page .task-row:first-child .focus-rule",{scaleX:0},{scaleX:1,duration:.78,ease:"power2.out"},4.5);
tl.fromTo("#inbound-page .task-row:last-child .focus-rule",{scaleX:0},{scaleX:1,duration:.78,ease:"power2.out"},8.65);
"""
body['outbound']=rail('半成品出口','复进口',True)+'''
<h2 class="center-title out-title"><span>境外灌装，</span><span class="lime">再运回国内</span></h2>
'''+photobox('out-visual','filling','无品牌瓶装产品在自动灌装线上的示意图','境外灌装场景示意')+'''
<div class="roundtrip">
  <div class="axis"><i class="axis-fill"></i></div>
  <div class="milestones">
    <div class="station"><i class="pin"></i><b>国内生产</b></div>
    <div class="station"><i class="pin"></i><b>海外灌装</b></div>
    <div class="station"><i class="pin"></i><b>复进口</b></div>
  </div>
</div>
<p class="route-finding">原产地还需按适用规则认定</p>
'''+footer('跨境保健品半成品的出口及复进口路线',3,True)
js['outbound']="""
tl.fromTo("#outbound-page .photo",{scale:1.035,x:0},{scale:1.105,x:14,duration:D,ease:"sine.inOut"},0);
tl.fromTo("#outbound-page .axis-fill",{scaleX:.02},{scaleX:1,duration:4.2,ease:"power1.inOut"},.3);
tl.fromTo("#outbound-page .station:nth-child(2) .pin",{scale:.68},{scale:1,duration:.40,ease:"back.out(1.5)"},2.1);
tl.fromTo("#outbound-page .route-finding",{opacity:0,y:15},{opacity:1,y:0,duration:.5,ease:"power2.out"},5.57);
"""
body['origin']=rail('原产地认定','非优惠原产地规则')+'''
<h2 class="center-title rule-title"><span>如何判断</span><span class="clay">实质性改变？</span></h2>
<section class="rule-card">
  <p class="card-kicker">基本标准</p>
  <h3>税则归类</h3>
  <p class="card-note">比较加工前后的税目</p>
  <i class="code-graphic" aria-hidden="true"></i>
</section>
<div class="bridge"><span>未能反映实质性改变时</span></div>
<section class="fork">
  <p class="fork-head">补充标准</p>
  <div class="criteria">
    <div class="criterion">加工工序<small>做了哪些关键加工</small></div>
    <div class="criterion">增值比例<small>加工带来多少增值</small></div>
  </div>
</section>
'''+footer('依据《进出口货物原产地条例》第三条、第六条',4)
js['origin']="""
tl.fromTo("#origin-page .rule-card h3",{y:14},{y:0,duration:.60,ease:"power2.out"},0);
tl.fromTo("#origin-page .code-graphic",{scaleX:.28,transformOrigin:"right center"},{scaleX:1,duration:2.9,ease:"sine.inOut"},.1);
tl.fromTo("#origin-page .bridge span",{opacity:.65},{opacity:1,duration:.5,ease:"power1.out"},5.8);
tl.fromTo("#origin-page .criteria",{y:16,opacity:.75},{y:0,opacity:1,duration:.75,ease:"power2.out"},6.1);
"""
body['records']=rail('申报材料','原产地核查')+'''
<h2 class="center-title records-title"><span>申报前，</span><span class="clay">留好三样资料</span></h2>
<div class="filmstrip">
  <div class="strip-frame"><img class="photo" src="assets/images/filling.jpg" alt="灌装工序示意"></div>
  <div class="strip-frame"><img class="photo" src="assets/images/bottle.jpg" alt="成品示意"></div>
  <div class="strip-frame"><img class="photo" src="assets/images/warehouse.jpg" alt="仓储物流示意"></div>
</div>
<ul class="records-list">
  <li class="record"><i class="tick"></i><b>工序记录</b><span class="desc">做过哪些加工</span></li>
  <li class="record"><i class="tick"></i><b>成本资料</b><span class="desc">价值如何形成</span></li>
  <li class="record"><i class="tick"></i><b>物流单证</b><span class="desc">货物怎么走</span></li>
</ul>
'''+footer('文章来源 · 跨境白皮书　　画面为生成示意图',5)
js['records']="""
tl.fromTo("#records-page .strip-frame .photo",{scale:1.015},{scale:1.10,duration:D,ease:"sine.inOut",stagger:.1},0);
const ticks=document.querySelectorAll("#records-page .tick");
[1.2,2.8,3.9].forEach((when,i)=>tl.fromTo(ticks[i],{opacity:0},{opacity:1,duration:.32,ease:"power2.out"},when));
"""
(root/'compositions').mkdir(exist_ok=True)
for id,s in x.items():
    style=' pine-page' if id=='outbound' else ''
    script=js[id].replace('duration:D','duration:'+str(round(s['duration']-.25,3)))
    (root/'compositions'/f'{id}.html').write_text(f'''<template>
  <div id="root" data-composition-id="{id}" data-width="1080" data-height="1920">
    <div id="{id}-page" class="page{style}">
{body[id]}
    </div>
  </div>
  <script>
  (() => {{
    const tl=gsap.timeline({{paused:true}});
    {script}
    window.__timelines=window.__timelines||{{}};
    window.__timelines.{id}=tl;
  }})();
  </script>
</template>
''',encoding='utf-8')
cues=[]
for i,c in enumerate(data['captions'],1):
    theme=' light' if c['scene']=='outbound' else ''
    cues.append(f'''    <div id="subtitle-{i:02d}" class="clip speech{theme}" data-track-index="0" data-start="{c['start']:.3f}" data-duration="{c['end']-c['start']:.3f}"><span>{escape(c['text'])}</span></div>''')
(root/'compositions/subtitles.html').write_text('''<template>
  <div id="root" data-composition-id="subtitles" data-width="1080" data-height="1920">
'''+ '\n'.join(cues)+'''
  </div>
  <script>
    window.__timelines=window.__timelines||{};
    window.__timelines.subtitles=gsap.timeline({paused:true});
  </script>
</template>
''',encoding='utf-8')
hosts=[]
for s in data['scenes']:
    id=s['id']
    hosts.append(f'  <div id="{id}" class="clip scene-host" data-composition-id="{id}" data-composition-src="compositions/{id}.html" data-start="{s["start"]}" data-duration="{s["duration"]}" data-track-index="0" data-track-kind="graphics" data-width="1080" data-height="1920"></div>')
html=f'''<!doctype html>
<html lang="zh-CN"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=1080,height=1920">
<title>海外装瓶，就算海外原产？</title>
<script src="assets/gsap.min.js"></script>
<style>
{css}
</style>
</head><body>
<div id="film" data-composition-id="main" data-start="0" data-duration="{duration}" data-width="1080" data-height="1920" data-fps="30">
{chr(10).join(hosts)}
  <div id="subtitles" class="clip caption-host" data-composition-id="subtitles" data-composition-src="compositions/subtitles.html" data-start="0" data-duration="{duration}" data-track-index="1" data-track-kind="captions" data-width="1080" data-height="1920"></div>
  <audio id="narration" class="clip" src="assets/audio/narration.wav" data-track-index="2" data-start="0" data-duration="{duration}" preload="auto"></audio>
  <audio id="score" class="clip" src="assets/audio/score.wav" data-track-index="3" data-start="0" data-duration="{duration}" preload="auto"></audio>
</div>
<script>
  window.__timelines=window.__timelines||{{}};
  window.__timelines.main=gsap.timeline({{paused:true}});
</script>
</body></html>
'''
(root/'index.html').write_text(html,encoding='utf-8')
# Keep the Chinese fonts with the film to make the same composition portable.
alltext=html+''.join(f.read_text(encoding='utf-8') for f in (root/'compositions').glob('*.html'))
chars=''.join(sorted({c for c in alltext if ord(c)>127}))+'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789 /?.-'
headers={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36'}
def get_font(family,weights,dest):
    query=urlencode({'family':family+':wght@'+weights,'text':chars})
    with urlopen(Request('https://fonts.googleapis.com/css2?'+query,headers=headers),timeout=25) as req:
        style=req.read().decode()
    url=re.search(r'url\((https://fonts\.gstatic\.com/[^)]+)\)',style)[1]
    with urlopen(Request(url,headers=headers),timeout=25) as req:
        payload=req.read()
    assert payload[:4] in (b'wOF2',b'wOFF',b'OTTO',b'\x00\x01\x00\x00')
    (media/'fonts'/dest).write_bytes(payload)
get_font('Noto Serif SC','500..900','display.woff2')
get_font('Noto Sans SC','400..900','text.woff2')
with urlopen('https://raw.githubusercontent.com/google/fonts/main/ofl/notoserifsc/OFL.txt',timeout=20) as req:
    (media/'fonts/OFL-Serif.txt').write_bytes(req.read())
print('Project ready',duration)

