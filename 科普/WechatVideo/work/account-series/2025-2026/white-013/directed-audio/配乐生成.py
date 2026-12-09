"""基于本目录固定原谱和导演镜头，采样重排；仅写本目录。"""
from pathlib import Path
import sys,json,hashlib
import numpy as np,soundfile as sf
p=Path(__file__).resolve().parent;kit=Path('F:/codex/WechatVideo/_kit');sys.path.insert(0,str(kit/'style-library/Lemo-Opuscar'));from core.audio import sampler as S
sha=lambda f:hashlib.sha256(f.read_bytes()).hexdigest(); cfg=json.loads((p/'编曲配置.json').read_text(encoding='utf8'));assert sha(p/'配乐原谱.json')==cfg['source_sha256'];src=json.loads((p/'配乐原谱.json').read_text(encoding='utf8'));frames=cfg['frames'];end=frames[-1]/30;notes=src['score']['melody'];source=[n['time'] for n in notes];targets=[f/30+.14 for f in frames[:-1]];selected=[]
for i,t in enumerate(targets):
 choices=range((selected[-1]+1 if selected else 0),len(source)-(len(targets)-i-1)); selected.append(min(choices,key=lambda j:abs(source[j]-t)))
a=[0.]+[source[i] for i in selected]+[end];b=[0.]+targets+[end];warp=lambda t:float(np.interp(t,a,b));S.seed(20261204);events=[];mapped=[];brief=src['brief'];lead=brief['lead'];harmony=brief['harmony'];bass=brief['bass']
for n in notes:
 t=warp(n['time']); duration=min(max(.08,warp(min(end,n['time']+n['duration']))-t),end-t-.02)
 if duration>.05:events.append((t,lead,n['pitch'],duration,.31,.25));mapped.append({'time':round(t,4),'pitch':n['pitch'],'duration':round(duration,4),'instrument':lead,'source_time':n['time']})
for sec in src['sections']:
 start=warp(sec['start']);stop=warp(sec['end']);chord=sec['chord']
 for j,pitch in enumerate(chord):events.append((start+.05+j*.09,harmony,pitch,min(2,max(.2,stop-start-.4)),.22,-.3))
 events.append((start+.03,bass,chord[0]-12,min(1,max(.2,stop-start-.1)),.27,-.12))
# Tail answers the handover with the same instruments and pitch vocabulary.
ending=([(end-2.35,69,.38),(end-1.72,67,.4),(end-1.,65,.7)] if lead=='vibraphone' else [(end-3.0,65,.42),(end-2.35,64,.45),(end-1.6,62,.8)])
for t,pitch,d in ending:events.append((t,lead,pitch,d,.19,.25));mapped.append({'time':round(t,4),'pitch':pitch,'duration':d,'instrument':lead,'purpose':'末镜短应答'})
audio=S.render(events,dur=end);peak=float(np.max(np.abs(audio)));audio*=min(.55/peak,1);fade=int(.75*S.SR);audio[:int(.3*S.SR)]*=np.linspace(0,1,int(.3*S.SR))[:,None];audio[-fade:]*=np.linspace(1,0,fade)[:,None];sf.write(p/'music.wav',audio,S.SR,subtype='PCM_16')
sections=[]; oldstarts=[warp(s['start']) for s in src['sections']]
for i,(x,y) in enumerate(zip(frames,frames[1:])):
 start=x/30;stop=y/30;idx=max([j for j,t in enumerate(oldstarts) if t<=start]+[0]);base=src['sections'][idx];sections.append({'start':start,'end':stop,'phase':cfg['actions'][i],'bpm':base['bpm'],'chord':base['chord'],'phrase':[n for n in mapped if start<=n['time']<stop],'action':{'focus':cfg['actions'][i],'action':cfg['actions'][i]}})
brief=dict(brief);brief.update(title=cfg['title'],theme=cfg['theme'],phases=cfg['actions'],scene_actions=[s['action'] for s in sections]); record={'version':'science-score-2.0','title':cfg['title'],'theme':cfg['theme'],'key':src['key'],'attempt':1,'brief':brief,'sections':sections,'score':{'melody':mapped,'harmony':[s['chord'] for s in sections],'timbre':src['score']['timbre']},'source':src['source'],'evaluation':{'status':'新采样重排完成，听评及正式混音待核','peak':peak,'musicSHA256':sha(p/'music.wav')},'arrangement':{'source_score_sha256':cfg['source_sha256'],'frame_boundaries':frames,'fps':30,'original_onsets':[source[i] for i in selected],'mapped_onsets':targets,'end_notes':ending,'seed':20261204,'policy':'复用本篇既有旋律音高与采样乐器，按新镜头调整入点；采样重演而非拼接原音频'}}
(p/'配乐创作.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf8');info={'wav_sha256':sha(p/'music.wav'),'原谱_sha256':cfg['source_sha256'],'脚本_sha256':sha(p/'配乐生成.py'),'采样器_sha256':sha(kit/'style-library/Lemo-Opuscar/core/audio/sampler.py'),'样本索引_sha256':sha(kit/'style-library/Lemo-Opuscar/core/audio/instruments/index.json'),'限制':'复现依赖本机固定采样资源与 Python 环境，自动指标不等于人工试听。','当前状态':'未经人工听审；保留正式混音空间。'};(p/'配乐来源与核对.json').write_text(json.dumps(info,ensure_ascii=False,indent=2),encoding='utf8');print(cfg['title'],sha(p/'music.wav'),len(audio)/S.SR)
