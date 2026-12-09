import sys,subprocess
from pathlib import Path
w=Path(r'F:\codex\WechatVideo');sys.path.insert(0,str(w/'_kit'));from setup_workspace import env
e=env();e['WW_MEDIA_ROOT']=str(w/'_kit/materials');py=w/'_kit/runtime/python/python.exe';ep=Path(__file__).parent
for a in ('record','prepare','music'):subprocess.run([str(py),'-B',str(ep/'historical_wrapper.py'),'audio.py',a,str(ep)],env=e,check=True)
