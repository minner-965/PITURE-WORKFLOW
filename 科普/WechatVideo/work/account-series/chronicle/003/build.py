from pathlib import Path
from html import escape
import shutil
import sys
ep=Path(__file__).resolve().parent
sys.path.insert(0,str(ep.parent))
from production import make_audio,stamps
work=ep.parents[2]
project=ep/'film'
assets=project/'assets'
assets.mkdir(parents=True,exist_ok=True)
release=work.parent/'outputs'/'公众号系列'/'检验检疫与跨境电商'
stem='003-2016-12-06-海关登记表只填打钩处够吗'
groups=[
    ['只填打钩的地方，够吗？'],
    ['二零一六年，','作者去办电商企业海关信息登记。','他发现，','先要看企业有没有报关权。'],
    ['没有报关权的企业，要填登记表。','作者到了现场才发现，','表上的勾，','并没有标出所有必填信息。'],
    ['已经有报关权，','还得看电子口岸的卡能不能用。','卡已激活，','当时可以在线变更企业类型','和店铺网址。'],
    ['卡没激活，','作者走的是现场录入，','还要补企业英文名称和地址。','今天办理，','要核对海关现行指引。'],
]
timing=make_audio(ep,groups,'process')
total=timing['duration']
body=[
    '<h1>只填打钩处，<br>就够了吗？</h1><div class="symbol"><b class="tick">✓</b><b class="empty">?</b></div>',
    '<h2>第一步，<br>先看报关权。</h2><div class="network"><div class="start">报关权</div><i class="stem"></i><i class="split"></i><div class="choices"><b>有</b><b>没有</b></div></div>',
    '<h2>没有报关权，<br>当时怎么填？</h2><div class="list"><div class="entry"><i>✓</i><b>登记表勾选项</b></div><div class="entry"><i></i><b>其他必填信息</b></div><div class="entry small">现场录入仍需补全</div></div>',
    '<h2>已有报关权，<br>还要看卡的状态。</h2><div class="terminal"><strong>已激活</strong><p>在线变更企业类型<br>填写店铺主页网址</p></div>',
    '<h2>卡未激活，<br>当年需现场录入。</h2><div class="fields"><div class="field"><b>企业英文名称</b><span>Name</span></div><div class="field"><b>企业英文地址</b><span>Address</span></div></div><p class="call">今天办理，核对海关现行指引。</p>',
]
colors=['ask','fork','notes','online','manual']
shots=[];caps=[];srt=[];anim=[]
for i,sc in enumerate(timing['scenes']):
    start,duration=sc['start'],sc['duration']
    shots.append(f'<section class="clip {colors[i]}" id="s{i}" data-track-kind="graphics" data-track-index="0" data-start="{start:.6f}" data-duration="{duration:.6f}"><header><b>海关登记旧案</b><time>2016.12.06</time></header>{body[i]}<footer><span>检验检疫与跨境电商</span><span>2016 年办理记录</span></footer></section>')
    for cue in sc['captions']:
        k=len(caps)+1
        text=escape(cue['text'])
        st,en=cue['start'],cue['end']
        light=' light' if i in (1,3) else ''
        caps.append(f'<p class="clip cap{light}" id="c{k}" data-track-kind="captions" data-track-index="1" data-start="{st:.6f}" data-duration="{en-st:.6f}">{text}</p>')
        srt.append(f'{k}\n{stamps(st)} --> {stamps(en)}\n{text}\n')
    cues=sc['captions']
    if i==0:
        anim.append('tl.fromTo(".ask .empty",{rotation:6,y:12},{rotation:0,y:0,duration:.65,ease:"back.out(1.2)"},.12);')
    if i==1:
        anim.append(f'tl.fromTo(".split",{{scaleX:.04,transformOrigin:"50% 0%"}},{{scaleX:1,duration:.55}},{cues[1]["start"]:.4f});')
        anim.append(f'tl.fromTo(".choices",{{y:15,opacity:.45}},{{y:0,opacity:1,duration:.5}},{cues[2]["start"]:.4f});')
    if i==2:
        anim.append(f'tl.fromTo(".entry:nth-child(2)",{{x:0,color:"#21233d"}},{{x:12,color:"#373c83",duration:.55}},{cues[-1]["start"]:.4f});')
    if i==3:
        anim.append(f'tl.fromTo(".terminal strong",{{scale:.9,transformOrigin:"0 50%"}},{{scale:1,duration:.5}},{cues[2]["start"]:.4f});')
    if i==4:
        anim.append(f'tl.fromTo(".fields",{{x:22}},{{x:0,duration:.64}},{cues[1]["start"]:.4f});')
        anim.append(f'tl.fromTo(".call",{{opacity:0,y:12}},{{opacity:1,y:0,duration:.45}},{cues[3]["start"]:.4f});')
css=(ep/'film.css').read_text('utf8')
page=f'<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>海关登记表只填打钩处够吗？</title><script src="assets/gsap.min.js"></script><style>{css}</style></head><body><main id="main" data-composition-id="main" data-width="1080" data-height="1920" data-fps="30" data-duration="{total:.6f}">{"".join(shots)}{"".join(caps)}<audio id="mix" class="clip" src="assets/mix.wav" data-start="0" data-duration="{total:.6f}" data-track-index="2" data-track-kind="audio"></audio></main><script>window.__timelines={{}};const tl=gsap.timeline({{paused:true}});{"".join(anim)}window.__timelines.main=tl;</script></body></html>'
(project/'index.html').write_text(page,'utf8')
(release/(stem+'.srt')).write_text('\n'.join(srt),'utf-8-sig')
shutil.copyfile(work/'wx-redesign/assets/gsap.min.js',assets/'gsap.min.js')
shutil.copyfile(work/'wx-redesign/hyperframes.json',project/'hyperframes.json')
print(f'{total:.2f}s / opener {timing["scenes"][0]["voiceEnd"]:.2f}s',flush=True)
