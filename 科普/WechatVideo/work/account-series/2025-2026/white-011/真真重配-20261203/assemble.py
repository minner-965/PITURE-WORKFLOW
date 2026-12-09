from pathlib import Path
import sys,json,re,html
p=Path(__file__).parent
scope=Path('F:/codex/WechatVideo/work/account-series/2025-2026')
sys.path[:0]=[str(scope),str(scope.parent/'chronicle'), 'F:/codex/矩阵制片/content']
from production import make_audio, stamps
from caption_display import display_captions
import botanical_plate
plan=json.loads((p/'plan.json').read_text(encoding='utf8'))
groups=[s['captions'] for s in plan['scenes']]
t=make_audio(p,groups,'field-guitar',original_music=p/'music.wav')
h=(p/'film/index.html').read_text(encoding='utf8')
h=re.sub(r'(<main\b[^>]*data-duration=")[^"]+',lambda m:m[1]+f'{t["duration"]:.6f}',h)
for i,sc in enumerate(t['scenes']):
 pattern=rf'(<section\b[^>]*id="shot{i}"[^>]*data-start=")[^"]+(" data-duration=")[^"]+'
 h,n=re.subn(pattern,lambda m:m[1]+f'{sc["start"]:.6f}'+m[2]+f'{sc["duration"]:.6f}',h)
 assert n==1,(i,n)
clips=json.loads((p/'素材断点.json').read_text(encoding='utf8'))
for clip in clips['clips']:
 clip['startFrame']=round(t['scenes'][clip['scene']]['start']*30)
(p/'素材断点.json').write_text(json.dumps(clips,ensure_ascii=False,indent=2),encoding='utf8')
clip=clips['clips'][0]; st=clip['startFrame']/30
h=re.sub(r'(<video id="fieldclip0"[^>]*data-start=")[^"]+',lambda m:m[1]+f'{st:.6f}',h)
flat=[c for s in t['scenes'] for c in s['captions']]
texts=display_captions([c['text'] for c in flat]);caps=[];srt=[];k=0
for i,s in enumerate(t['scenes']):
 for c in s['captions']:
  k+=1; txt=texts[k-1]; a,b=c['start'],c['end']; tone=' bright' if i in (1,4) else ''
  caps.append(f'<p class="clip cap{tone}" id="caption{k}" data-track-kind="captions" data-track-index="1" data-start="{a:.6f}" data-duration="{b-a:.6f}">{html.escape(txt)}</p>')
  srt.append(f'{k}\n{stamps(a)} --> {stamps(b)}\n{txt}\n')
h,n=re.subn(r'<p class="clip cap[^>]*id="caption1".*?(?=<audio id="mix")',''.join(caps),h,flags=re.S);assert n==1
h=re.sub(r'(<audio id="mix"[^>]*data-duration=")[^"]+',lambda m:m[1]+f'{t["duration"]:.6f}',h)
anim=botanical_plate.animate(t['scenes'],p)
h,n=re.subn(r'(const tl=gsap.timeline\(\{paused:true\}\);).*?(window.__timelines.main=tl;)',lambda m:m[1]+anim+m[2],h,flags=re.S);assert n==1
(p/'film/index.html').write_text(h,encoding='utf8')
(p/'字幕.srt').write_text('\n'.join(srt),encoding='utf-8-sig')
print('duration',t['duration'],'levels',t['mixLevels'])
