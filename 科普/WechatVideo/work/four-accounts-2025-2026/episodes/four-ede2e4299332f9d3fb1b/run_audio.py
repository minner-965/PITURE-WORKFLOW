import sys,subprocess
from pathlib import Path
w=Path(r'F:\codex\WechatVideo');sys.path.insert(0,str(w/'_kit'));from setup_workspace import env
e=env();e['WW_MEDIA_ROOT']=str(w/'_kit/materials');py=w/'_kit/runtime/python/python.exe';s=Path(r'F:\codex\.agents\skills\wanwuhui-science-video\scripts');ep=Path(__file__).parent
for a in ('record','prepare','music'):subprocess.run([str(py),'-B',str(s/'audio.py'),a,str(ep)],env=e,check=True)
