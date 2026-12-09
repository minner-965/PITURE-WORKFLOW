from html import escape
from pathlib import Path
import json
import shutil
import sys

ep=Path(__file__).resolve().parent
sys.path.insert(0,str(ep.parent))
from production import make_audio,stamps
work=ep.parents[2]
release=work.parent/'outputs'/'公众号系列'/'检验检疫与跨境电商'
release.mkdir(parents=True,exist_ok=True)
project=ep/'film'
stem='002-2016-09-11-同是日本食品单证为何不同'
groups=[
    ['一套单证就够吗？'],
    ['二零一六年，','这篇文章拿日本精米和水产品','做了个对照。','两边都提到了一份材料，','就是原产地证明。'],
    ['先看精米。','作者列了获准的加工厂名单、','植物检疫证书，','还有熏蒸证明。'],
    ['再看水产品。','原文列的材料里，','有官方卫生证书，','也有放射性物质检测合格证明。'],
    ['所以，同一个产地，','换个商品，','单证清单就可能跟着变。','今天办进口，','还得核对现行要求。'],
]
timing=make_audio(ep,groups,'comparison')
total=timing['duration']
scenes=timing['scenes']
def photo(name):
    return f'<figure><img src="assets/{name}.jpg" alt=""></figure>'
content=[
    photo('pair')+'<h1>一套单证<br><span>就够吗？</span></h1>',
    '<h2>两份清单，<br><em>一项相同。</em></h2><div class="diagram"><div class="ends"><b>精米</b><b>水产品</b></div><i class="branch"></i><strong class="same">原产地证明</strong></div>',
    photo('rice')+'<span class="product">日本精米</span><div class="rows"><div class="material">获准的加工厂名单</div><div class="material">植物检疫证书</div><div class="material">熏蒸证明</div></div>',
    photo('fish')+'<span class="product">日本水产品</span><div class="rows"><div class="material">官方卫生证书</div><div class="material">放射性物质检测合格证明</div></div>',
    '<h2>产地相同，<br><strong>清单会变。</strong></h2><div class="axis"></div><p class="reminder">今天办理进口，<br>核对现行准入和单证要求。</p>',
]
classes=['feature','common','rice','fish','close']
rendered=[]
captions=[]
srt=[]
anim=[]
for i,scene in enumerate(scenes):
    begin,dur=scene['start'],scene['duration']
    rendered.append(f'<section id="s{i}" class="clip {classes[i]}" data-track-kind="graphics" data-track-index="0" data-start="{begin:.6f}" data-duration="{dur:.6f}"><header><b>进口单证对照</b><i class="dash"></i><time>2016.09.11</time></header>{content[i]}<footer><span>检验检疫与跨境电商</span><span>2016 年原文回顾</span></footer></section>')
    for cue in scene['captions']:
        k=len(captions)+1
        text=escape(cue['text'])
        begin_c,end_c=cue['start'],cue['end']
        light=' light' if i in (0,4) else ''
        captions.append(f'<p id="c{k}" class="clip cap{light}" data-track-kind="captions" data-track-index="1" data-start="{begin_c:.6f}" data-duration="{end_c-begin_c:.6f}"><span>{text}</span></p>')
        srt.append(f'{k}\n{stamps(begin_c)} --> {stamps(end_c)}\n{text}\n')
    if i in (0,2,3):
        anim.append(f'tl.fromTo("#s{i} img",{{scale:1.015,x:0}},{{scale:1.085,x:{7 if i!=3 else -9},duration:{dur:.4f},ease:"none"}},{begin:.4f});')
    if i==1:
        m=scene['captions'][2]['start']
        anim.append(f'tl.fromTo("#s1 .branch",{{scaleY:.1,transformOrigin:"50% 0%"}},{{scaleY:1,duration:.6,ease:"power2.out"}},{m:.4f});')
        m=scene['captions'][-1]['start']
        anim.append(f'tl.fromTo("#s1 .same",{{y:18,opacity:.62}},{{y:0,opacity:1,duration:.48,ease:"power2.out"}},{m:.4f});')
    if i in (2,3):
        starts=[cue['start'] for cue in scene['captions'][-(3 if i==2 else 2):]]
        for j,m in enumerate(starts,1):
            anim.append(f'tl.fromTo("#s{i} .material:nth-child({j})",{{x:0,color:"#102924"}},{{x:16,color:"#16543b",duration:.4,ease:"sine.inOut"}},{m:.4f});')
    if i==4:
        anim.append(f'tl.fromTo("#s4 .axis",{{scaleX:0}},{{scaleX:1,duration:1.0,ease:"power2.inOut"}},{begin+.39:.4f});')
        m=scene['captions'][-2]['start']
        anim.append(f'tl.fromTo("#s4 .reminder",{{y:20,opacity:0}},{{y:0,opacity:1,duration:.45}},{m:.4f});')
css=(ep/'film.css').read_text('utf8')
page=f'<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>一套单证就够吗？</title><script src="assets/gsap.min.js"></script><style>{css}</style></head><body><main id="main" data-composition-id="main" data-width="1080" data-height="1920" data-fps="30" data-duration="{total:.6f}">{"".join(rendered)}{"".join(captions)}<audio id="mix" class="clip" src="assets/mix.wav" data-track-index="2" data-track-kind="audio" data-start="0" data-duration="{total:.6f}"></audio></main><script>window.__timelines={{}};const tl=gsap.timeline({{paused:true}});{"".join(anim)}window.__timelines.main=tl;</script></body></html>'
(project/'index.html').write_text(page,'utf8')
(release/(stem+'.srt')).write_text('\n'.join(srt),'utf-8-sig')
shutil.copyfile(work/'wx-redesign/assets/gsap.min.js',project/'assets/gsap.min.js')
shutil.copyfile(work/'wx-redesign/hyperframes.json',project/'hyperframes.json')
print(f'{total:.2f}s / opener {scenes[0]["voiceEnd"]:.2f}s',flush=True)
