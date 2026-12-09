import json,hashlib,subprocess
from pathlib import Path
p=Path(__file__).parent;t=json.loads((p/'timing.json').read_text(encoding='utf8'));ff=Path(r'F:\codex\WechatVideo\work\hyperframes-tools\ffmpeg\bin\ffmpeg.exe')
for sec in (1,10,25,29,37,47,59):
 for prefix in (['qa','qa-final'] if sec in (10,25,59) else ['qa']):
  subprocess.run([str(ff),'-v','error','-y','-ss',str(sec),'-i',str(p/'成片.mp4'),'-frames:v','1','-vf','scale=324:576',str(p/f'{prefix}-{sec}.jpg')],check=True)
rows=[]
for i,c in enumerate(t['cues'],1):
 a=json.loads((p/f'mix-{i:02}.asr.json').read_text(encoding='utf8'))
 rows.append({'line':i,'start':c['start'],'end':c['end'],'expected':c['text'],'sensevoice_mixed':a['text'],'frame':f'最新字幕-{i:02}.jpg'})
film=hashlib.sha256((p/'成片.mp4').read_bytes()).hexdigest();(p/'混音逐句机器识别.json').write_text(json.dumps({'filmSHA256':film,'method':'SenseVoice 对最终 MP4 分句混音转写；非人工听审','results':rows},ensure_ascii=False,indent=2)+'\n',encoding='utf8')
