from pathlib import Path
from difflib import SequenceMatcher
from html import escape
from math import ceil
import json
import re
import shutil
import subprocess
import sys
import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfilt
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from arrange import create_score

ep = Path(__file__).resolve().parent
work = ep.parents[2]
project = ep/'film'
assets = project/'assets'
assets.mkdir(parents=True,exist_ok=True)
release = work.parent/'outputs'/'公众号系列'/'检验检疫与跨境电商'
release.mkdir(parents=True,exist_ok=True)
stem = '001-2016-09-09-日本奶粉品牌与进口准入'
ff = str(work/'hyperframes-tools/ffmpeg/bin/ffmpeg.exe')
fps, sr = 30, 24000

def clean(text):
    return ''.join(re.findall(r'[\u3400-\u9fffA-Za-z0-9]',text))

def timing(reference,asr):
    target = ''.join(asr['tokens'])
    observed = [t for t,token in zip(asr['timestamps'],asr['tokens']) for _ in token]
    ixs = []
    vals = []
    for a,b,n in SequenceMatcher(None,reference,target,autojunk=False).get_matching_blocks():
        for j in range(n):
            if b+j < len(observed):
                ixs.append(a+j)
                vals.append(observed[b+j])
    if not ixs:
        raise ValueError('No recognized text matched this narration')
    return np.interp(np.arange(len(reference)),ixs,vals)

def stamp(time):
    n = round(time*1000)
    return f'{n//3600000:02}:{n//60000%60:02}:{n//1000%60:02},{n%1000:03}'

def caption(text):
    text = text.replace('二零一六年九月','2016 年 9 月')
    if len(text) <= 16:
        return [text]
    for sep in '，、？。':
        idxs = [i+1 for i,c in enumerate(text[:-1]) if c==sep]
        if idxs:
            pos=min(idxs,key=lambda i: abs(i-len(text)/2))
            if 4<=pos<=len(text)-4:
                return [text[:pos],text[pos:]]
    return [text]

labels = ['日本有售，<br>国内超市为何少见？','原文里的五个品牌','日本原产乳粉的<br>一般贸易准入','同一罐奶粉，两条路','那网上下单呢？','产地与进口渠道']
names = ['cover','brands','port','parcel','ecom','end']
entries = [
    ['国内超市为何少见？'],
    ['文章点了五个名字，','明治和森永就在其中。'],
    ['文中说，当时日本原产的','婴幼儿配方乳粉，','还没有取得一般贸易准入。'],
    ['同样是一罐奶粉，','超市成批进货，','和个人从日本寄回来，','走的是两种渠道。'],
    ['那网上下单呢？','作者把跨境电商零售进口，','单独拿出来讨论。'],
    ['今天重读这篇旧文，先问两件事。','奶粉产自哪里？','又是通过哪种渠道进口的？','实际办理时，','还得查最新的准入要求。'],
]
lines = (ep/'source-lines.txt').read_text('utf8').splitlines()
assert len(lines) == len(entries)
rubrics = ['2016 年的日本奶粉','文章索引','2016 年原文记载','进口渠道','第三种情形','旧文里的两个问题']
brands = ['明治','森永','固力果','和光堂','雪印']
audio = []
scenes = []
markers = []
captions = []
srt = []
anim = []
metadata = []
clock = 0
def plate(key):
    return f'<figure class="plate"><img src="assets/{key}.jpg" alt=""></figure>'
for shot,i in enumerate((0,2,1,3,4,5)):
    layout,groups = names[i],entries[i]
    fn = (ep/'hook/intro.wav') if i==0 else ep/('hook' if i==1 else 'dry')/f'line_{i+1}.wav'
    rate,src = wavfile.read(fn)
    assert rate==sr and src.ndim==1
    measured = json.loads(fn.with_suffix('.asr.json').read_text('utf8'))
    spoken = '国内超市为何少见？' if i==0 else lines[i]
    expected = clean(spoken)
    assert clean(''.join(groups)) == expected
    onset = timing(expected,measured)
    x = src.astype(np.float32)/32768
    x = sosfilt(butter(2,55,fs=sr,btype='highpass',output='sos'),x)
    nz = np.flatnonzero(np.abs(x)>.003)
    right = min(len(x),nz[-1]+int(sr*.12)+1)
    x = x[:right]
    edge = min(115,len(x)//2)
    x[:edge]*=np.linspace(0,1,edge)
    x[-edge:]*=np.linspace(1,0,edge)
    lead = .055 if i==0 else .21
    tail = .15 if i==0 else (.31 if i<5 else .81)
    frames = ceil((lead+len(x)/sr+tail)*fps)
    dur = frames/fps
    buf = np.zeros(round(frames*sr/fps),np.float32)
    pos = round(lead*sr)
    buf[pos:pos+len(x)] = x
    audio.append(buf)
    begin = clock/fps
    hi = f'<h1 class="title">{labels[i]}</h1>'
    if i==0:
        body = hi+plate('tin')
        anim.append('tl.fromTo("#s0 .plate", {clipPath:"inset(0 0 2% 0)"}, {clipPath:"inset(0% 0% 0% 0%)",duration:.45,ease:"power2.out"},0);')
    elif i==1:
        body = hi+'<div class="types">'+''.join(f'<div class="brand" id="name{j}"><i class="num">0{j+1}</i><b>{word}</b></div>' for j,word in enumerate(brands))+'</div>'
        for j,word in enumerate(brands):
            if word not in expected:
                continue
            moment = begin+lead+float(onset[expected.index(word)])
            anim.append(f'tl.fromTo("#name{j} b",{{color:"#f5e4c4",x:0}},{{color:"#ffad78",x:20,duration:.28,yoyo:true,repeat:1,ease:"sine.inOut"}},{max(begin,moment-.08):.4f});')
    elif i==2:
        body = plate('harbor')+hi
    elif i==3:
        body = hi+plate('parcel')+'<div class="pair"><b>超市进货</b><i></i><b>个人邮寄</b></div>'
    elif i==4:
        body = hi+'<div class="ticket"><small>购买方式</small><h2>线上下单</h2><div class="perforation"></div><small>文章讨论的渠道</small><h2>跨境电商<br>零售进口</h2></div>'
        anim.append(f'tl.fromTo("#s{i} .ticket",{{y:75,rotation:2}},{{y:0,rotation:-2,duration:.74,ease:"power2.out"}},{begin:.4f});')
    else:
        body = '<div class="summary"><span>产地</span><i>×</i><span>渠道</span></div><p class="line">办理前，核对最新准入要求</p>'
        anim.append(f'tl.fromTo("#s{i} .summary",{{y:16}},{{y:0,duration:1.8,ease:"power2.out"}},{begin:.4f});')
        for selector,word in [('first-child','产自哪里'),('last-child','哪种渠道')]:
            when=begin+lead+float(onset[expected.index(word)])
            anim.append(f'tl.fromTo("#s{i} .summary span:{selector}",{{color:"#172c46"}},{{color:"#af3b25",duration:.42,ease:"sine.inOut"}},{when:.4f});')
        anim.append(f'tl.fromTo("#s{i} .line",{{opacity:0}},{{opacity:1,duration:.5}},{begin+lead+float(onset[expected.index("实际办理")]):.4f});')
    scenes.append(f'<section id="s{i}" class="clip {layout}" data-track-kind="graphics" data-track-index="0" data-start="{begin:.6f}" data-duration="{dur:.6f}"><header class="pagehead"><span>口岸旧闻</span><span class="date">2016 · 09 · 09</span></header><div class="rubric">{rubrics[i]}</div>{body}<footer class="foot"><span>检验检疫与跨境电商</span><span class="folio">{shot+1} / 6</span></footer></section>')
    if i in (0,2,3):
        anim.append(f'tl.fromTo("#s{i} img",{{scale:1.01,x:0}},{{scale:1.075,x:{-9 if i==2 else 7},duration:{dur:.5f},ease:"none"}},{begin:.4f});')
    offsets=np.cumsum([0]+[len(clean(t)) for t in groups[:-1]])
    local=[max(.015,float(onset[int(n)])-.07) for n in offsets]
    for j,txt in enumerate(groups):
        start=begin+lead+local[j]
        end=begin+lead+(local[j+1] if j+1<len(groups) else len(x)/sr+.09)
        words=caption(txt)
        k=len(captions)+1
        light=' light' if i in (1,4) else ''
        captions.append(f'<p id="c{k}" class="cap clip{light}" data-track-kind="captions" data-track-index="1" data-start="{start:.6f}" data-duration="{end-start:.6f}">'+''.join('<span>'+escape(t)+'</span>' for t in words)+'</p>')
        srt.append(f'{k}\n{stamp(start)} --> {stamp(end)}\n'+'\n'.join(words)+'\n')
    metadata.append(dict(start=begin,duration=dur,spoken=spoken,asr=measured['text']))
    clock+=frames

total=clock/fps
voice=ep/'narration.wav'
wavfile.write(voice,sr,(np.concatenate(audio).clip(-.999,.999)*32767).astype(np.int16))
if not (ep/'music.wav').exists() or abs(wavfile.read(ep/'music.wav',mmap=True)[1].shape[0]/48000-total)>.001:
    create_score(work,ep/'music.wav',total)
def run(*args):
    subprocess.run([ff,'-hide_banner','-loglevel','error','-y',*map(str,args)],check=True)
def gain_for(path,target):
    meas=subprocess.run([ff,'-hide_banner','-i',str(path),'-af','loudnorm=I=-16:TP=-2:LRA=10:print_format=json','-f','null','-'],capture_output=True,check=True)
    stats=json.loads(re.search(rb'\{\s*"input_i".*?\}',meas.stderr,re.S).group())
    return min(target-float(stats['input_i']), -2.0-float(stats['input_tp']))
vg,mg = gain_for(voice,-16.5),gain_for(ep/'music.wav',-26.0)
# A second copy of the speech envelope ducks only the score under spoken words.
filters=f'[0:a]volume={vg:.3f}dB,aresample=48000,pan=stereo|c0=c0|c1=c0,asplit[v][key];[1:a]volume={mg:.3f}dB[m];[m][key]sidechaincompress=threshold=0.032:ratio=2:attack=60:release=320:mix=0.6[b];[v][b]amix=inputs=2:normalize=0,alimiter=limit=0.91:latency=1[a]'
run('-i',voice,'-i',ep/'music.wav','-filter_complex',filters,'-map','[a]','-ar','48000','-c:a','pcm_s16le','-t',f'{total:.6f}',assets/'mix.wav')
for name in ['tin','harbor','parcel']:
    shutil.copyfile(ep/'assets'/(name+'.jpg'),assets/(name+'.jpg'))
shutil.copyfile(work/'wx-redesign/assets/gsap.min.js',assets/'gsap.min.js')
shutil.copyfile(work/'wx-redesign/hyperframes.json',project/'hyperframes.json')
css=(ep/'film.css').read_text('utf8').replace('"Microsoft YaHei","DengXian"', '"Archive Sans"').replace('"SimSun"', '"Archive Serif"')
css='@font-face{font-family:"Archive Sans";src:url("assets/fonts/sans.woff2");font-weight:100 900;font-display:block}@font-face{font-family:"Archive Serif";src:url("assets/fonts/serif.woff2");font-weight:100 900;font-display:block}'+css
page=f'<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>一罐奶粉，为何难进超市？</title><script src="assets/gsap.min.js"></script><style>{css}</style></head><body><main id="main" data-composition-id="main" data-width="1080" data-height="1920" data-fps="30" data-duration="{total:.6f}">{"".join(scenes)}{"".join(captions)}<audio id="sound" class="clip" src="assets/mix.wav" data-track-kind="audio" data-start="0" data-duration="{total:.6f}" data-track-index="2"></audio></main><script>window.__timelines={{}};const tl=gsap.timeline({{paused:true}});{"".join(anim)}window.__timelines.main=tl;</script></body></html>'
(project/'index.html').write_text(page,'utf8')
(release/(stem+'.srt')).write_text('\n'.join(srt),'utf-8-sig')
(ep/'timing.json').write_text(json.dumps(dict(duration=total,scenes=metadata,voiceGain=vg,musicGain=mg),ensure_ascii=False,indent=2),'utf8')
for source,filename in [(ep/'old-sample.wav','配音对照-A-原版MeloTTS'),(ep/'hook/line_1.wav','配音对照-B-新版Qwen3')]:
    loud=gain_for(source,-18)
    run('-i',source,'-af',f'volume={loud:.3f}dB','-ar','48000','-c:a','libmp3lame','-b:a','160k',release/(filename+'.mp3'))
print('Duration',total,'s. Speech gain',round(vg,2),'dB; music',round(mg,2),'dB.',flush=True)
