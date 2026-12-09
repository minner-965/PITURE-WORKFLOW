import json,subprocess,os,sys
from pathlib import Path
p=Path(__file__).parent;t=json.loads((p/'timing.json').read_text(encoding='utf8'));ff=Path(r'F:\codex\WechatVideo\work\hyperframes-tools\ffmpeg\bin\ffmpeg.exe');py=Path(r'F:\codex\WechatVideo\_kit\runtime\python\python.exe');check=Path(r'F:\codex\WechatVideo\work\account-series\chronicle\check_speech.py')
for i,c in enumerate(t['cues'],1):
 mid=(c['start']+c['end'])/2
 subprocess.run([str(ff),'-v','error','-y','-ss',str(mid),'-i',str(p/'成片.mp4'),'-frames:v','1','-vf','scale=324:576',str(p/f'最新字幕-{i:02}.jpg')],check=True)
 subprocess.run([str(ff),'-v','error','-y','-ss',str(max(0,c['start']-.05)),'-to',str(min(t['duration'],c['end']+.05)),'-i',str(p/'成片.mp4'),'-vn','-ac','1','-ar','16000',str(p/f'mix-{i:02}.wav')],check=True)
for tm,name in [(0.2,'最新首帧'),(min(29,t['duration']-.2),'最新29秒'),(t['duration']-.15,'最新尾帧')]:subprocess.run([str(ff),'-v','error','-y','-ss',str(tm),'-i',str(p/'成片.mp4'),'-frames:v','1','-vf','scale=324:576',str(p/f'{name}.jpg')],check=True)
# Replace legacy screenshot with the corresponding latest frame so it cannot be mistaken for current output.
import shutil
shutil.copyfile(p/'最新29秒.jpg',p/'qa-29.jpg')
e=dict(os.environ,PYTHONPATH=r'F:\codex\WechatVideo\work\revision-tools\pylib',PYTHONUTF8='1');subprocess.run([str(py),'-X','utf8',str(check),*[str(p/f'mix-{i:02}.wav') for i in range(1,len(t['cues'])+1)]],env=e,check=True)


