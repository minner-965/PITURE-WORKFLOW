import hashlib,json,subprocess
from pathlib import Path
p=Path(__file__).resolve().parent;a=p/'archive-pre-no-links';ff=Path(r'F:\codex\WechatVideo\work\hyperframes-tools\ffmpeg\bin\ffmpeg.exe')
for n in ('narration.wav','music.wav'):
 out=p/(n+'.tmp.wav'); graph='[0:a]atrim=start=0:end=22.4,asetpts=PTS-STARTPTS[a];[0:a]atrim=start=25.7666666667,asetpts=PTS-STARTPTS[b];[a][b]concat=n=2:v=0:a=1[out]';subprocess.run([str(ff),'-v','error','-y','-i',str(a/n),'-filter_complex',graph,'-map','[out]','-c:a','pcm_s16le',str(out)],check=True);out.replace(p/n)
plan=json.loads((a/'plan.json').read_text('utf-8-sig')); plan['scenes'][3]['lines']=['如果产品信息一致，请立即停止使用。'];plan['scenes'][3]['media']='media/onscreen-card.png';plan['scenes'][3]['headline']='信息一致，立即停用';plan['scenes'][3]['credit']='海关总署进出口食品安全局 · 2026年11月24日';plan['summary']='海关通报特定样品检出蜡样芽胞杆菌呕吐毒素；核对品名、生产日期和批号，信息一致立即停用。';(p/'plan.json').write_text(json.dumps(plan,ensure_ascii=False,indent=2)+'\n','utf8');(p/'source-lines.txt').write_text('\n'.join(x for s in plan['scenes'] for x in s['lines'])+'\n','utf8')
t=json.loads((a/'timing.json').read_text('utf-8-sig'));t['cues']=[c for c in t['cues'] if not (22.49<=c['start']<25.7)]
for c in t['cues']:
 if c['start']>=25.7:c['start']=round(c['start']-(101/30),4);c['end']=round(c['end']-(101/30),4)
for s in t['scenes']:
 if s['start']>=25.7:s['start']-=101/30
 if s['end']>=25.7:s['end']-=101/30
t['duration']-=101/30;t['planSHA256']=hashlib.sha256((p/'plan.json').read_bytes()).hexdigest();t['narrationSHA256']=hashlib.sha256((p/'narration.wav').read_bytes()).hexdigest();(p/'timing.json').write_text(json.dumps(t,ensure_ascii=False,indent=2)+'\n','utf8')
chart=json.loads((p/'picture-plan.json').read_text('utf-8-sig'));chart['planSHA256']=t['planSHA256'];(p/'picture-plan.json').write_text(json.dumps(chart,ensure_ascii=False,indent=2)+'\n','utf8')
