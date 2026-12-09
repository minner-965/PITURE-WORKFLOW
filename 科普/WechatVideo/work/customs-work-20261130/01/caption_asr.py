import sys,json,subprocess
from pathlib import Path
w=Path(r'F:\codex\WechatVideo');ep=w/'work/customs-work-20261130/01';sys.path.insert(0,str(w/'_kit'));from setup_workspace import env
e=env();t=json.loads((ep/'timing.json').read_text('utf8'));ff=w/'work/hyperframes-tools/ffmpeg/bin/ffmpeg.exe'; paths=[]
for i,c in enumerate(t['cues']):
 p=ep/f'caption-segment-{i+1}.wav';paths.append(p);subprocess.run([str(ff),'-v','error','-y','-ss',str(c['start']),'-to',str(c['end']),'-i',str(ep/'narration.wav'),str(p)],check=True)
subprocess.run([str(w/'_kit/runtime/python/python.exe'),str(w/'work/account-series/chronicle/check_speech.py'),*[str(x) for x in paths]],env=e,check=True)
