from pathlib import Path
from array import array
from html import escape
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import csv, json, math, re, subprocess, wave

root = Path('work/wx-video')
assets = root / 'assets'
ffmpeg = Path('work/hyperframes-tools/ffmpeg/bin/ffmpeg.exe').resolve()
lines = json.loads((root/'voice.json').read_text(encoding='utf-8-sig'))
phrases = [
    ['保健品半成品', '在海外灌装后再进口', '就能算海外原产吗？'],
    ['原文讨论两条路线', '海外半成品到国内灌装', '或者国产半成品到国外灌装后', '再运回国内'],
    ['第一条要核对仓内允许的作业范围', '能换包装', '不代表能进行生产性灌装'],
    ['第二条要判断加工', '有没有造成实质性改变', '税则归类是基本标准', '必要时再看加工工序或增值比例'],
    ['申报前，留好加工记录', '成本资料和物流单证', '原产地，要靠证据说话'],
]
rate, duration, tempo = 24000, 36.7, 1.32
starts, scene_ends = [0.12, 6.0, 13.8, 20.6, 29.4], [5.8, 13.6, 20.4, 29.2, 36.7]
n_samples = round(duration*rate)
voice = array('h',[0])*n_samples
cues = []
for idx,(line,texts,start,scene_end) in enumerate(zip(lines,phrases,starts,scene_ends),1):
    pcm = subprocess.check_output([
        str(ffmpeg), '-v', 'error', '-i', str(assets/f'voice-{idx}.wav'),
        '-af', f'atempo={tempo},highpass=f=85', '-ac','1','-ar',str(rate),'-f','s16le','-',
    ])
    speech = array('h')
    speech.frombytes(pcm)
    offset = round(start * rate)
    voice[offset:offset+len(speech)] = array('h',(int(s*.88) for s in speech))
    with Path(f'work/timings-{idx}.csv').open(encoding='utf-8-sig') as stream:
        wordtimes = [(int(pos),float(t)) for pos,t in csv.reader(stream)]
    entries = []
    cursor = 0
    for caption in texts:
        at = line.index(caption,cursor)
        cursor = at + len(caption)
        word = min(wordtimes,key=lambda word:abs(word[0]-at))
        # SAPI's position clock runs 1.25x faster than the WAV output.
        cue_start = max(start,start + word[1] * .8 / tempo - .07)
        entries.append((round(cue_start,3),caption))
    end_at = min(scene_end-.08,start+len(speech)/rate+.27)
    for i,(at,caption) in enumerate(entries):
        until = entries[i+1][0]-.015 if i+1 < len(entries) else end_at
        assert until-at > .63,(caption,until-at)
        cues.append((at,round(until,3),caption))

music = array('h',[0])*n_samples
chords = [(110,164.81,261.63),(98,146.83,246.94),(87.31,130.81,220),(98,146.83,233.08)]
for i in range(n_samples):
    t = i/rate
    notes = chords[int(t/4.6)%4]
    swell = math.sin(math.pi*(t%4.6)/4.6)**.75
    pad = swell * sum(weight*math.sin(math.tau*note*t) for weight,note in zip((.43,.24,.18),notes))
    chime = 0
    for hit in (.06,5.8,13.6,20.4,29.2):
        d=t-hit
        if 0<=d<.65:
            chime=math.sin(math.tau*587.33*d)*math.exp(-8*d)*min(1,d*160)*.9
            break
    music[i] = int((pad*470+chime*630)*min(1,(duration-t)*.65))
def write_audio(name,data):
    with wave.open(str(assets/name),'wb') as wav:
        wav.setparams((1,2,rate,0,'NONE','not compressed'))
        wav.writeframes(data.tobytes())
write_audio('voiceover.wav',voice)
write_audio('bgm.wav',music)

def stamp(secs):
    msec=round(secs*1000)
    mins, remainder=divmod(msec,60000)
    sec, ms=divmod(remainder,1000)
    return f'00:{mins:02d}:{sec:02d},{ms:03d}'
srt='\n\n'.join(f'{idx}\n{stamp(a)} --> {stamp(b)}\n{cap}' for idx,(a,b,cap) in enumerate(cues,1))+'\n'
(root/'captions.srt').write_text(srt,encoding='utf-8-sig')
Path('outputs/跨境保健品半成品-中文字幕.srt').write_text(srt,encoding='utf-8-sig')

main = root/'index.html'
html=main.read_text(encoding='utf-8')
get_clip = lambda ix,a,b,cap: f'    <div id="caption-{ix:02d}" class="clip caption-cue" data-start="{a:.3f}" data-duration="{b-a:.3f}" data-track-index="0"><span>{escape(cap)}</span></div>'
caption_html='\n'.join(get_clip(ix,a,b,cap) for ix,(a,b,cap) in enumerate(cues,1))
(root/'compositions/captions.html').write_text(f'''<template>
  <div id="root" data-composition-id="captions" data-width="1080" data-height="1920">
{caption_html}
  </div>
  <script>
    window.__timelines = window.__timelines || {{}};
    window.__timelines.captions = gsap.timeline({{paused:true}});
  </script>
</template>
''',encoding='utf-8')
html=html.replace('</style>',''' .caption-cue{position:absolute;top:1142px;left:128px;width:652px;text-align:center}
 .caption-cue span{display:inline-block;max-width:100%;padding:12px 20px 14px;background:#071321;border:1px solid #496176;border-radius:13px;color:#f4f7fe;font-size:34px;line-height:1.33;font-weight:700}
</style>''',1)
html=re.sub(r'  <audio id="narration".*?</audio>','''  <div id="captions" class="clip" data-composition-id="captions" data-composition-src="compositions/captions.html" data-start="0" data-duration="36.7" data-track-index="1" data-track-kind="captions" data-width="1080" data-height="1920"></div>
  <audio id="voiceover" class="clip" src="assets/voiceover.wav" data-start="0" data-duration="36.7" data-track-index="2" preload="auto"></audio>
  <audio id="bgm" class="clip" src="assets/bgm.wav" data-start="0" data-duration="36.7" data-track-index="3" preload="auto"></audio>''',html,flags=re.S)
main.write_text(html,encoding='utf-8')

tokens = ''.join(f.read_text(encoding='utf-8') for f in [main,*root.glob('compositions/*.html')])
subset = ''.join(sorted({c for c in tokens if ord(c)>127}))+'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789 ?.-'
query = urlencode({'family':'Noto Sans SC:wght@400..900','text':subset})
headers={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36'}
with urlopen(Request('https://fonts.googleapis.com/css2?'+query,headers=headers),timeout=18) as response:
    css=response.read().decode()
url=re.search(r'url\((https://fonts\.gstatic\.com/[^)]+)\)',css)[1]
with urlopen(Request(url,headers=headers),timeout=18) as response:
    (assets/'fonts/noto-sans-sc.woff2').write_bytes(response.read())
print(f'{len(cues)} subtitle cues prepared')

