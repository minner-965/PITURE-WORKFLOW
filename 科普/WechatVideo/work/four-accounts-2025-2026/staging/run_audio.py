import sys,subprocess
from pathlib import Path
w=Path(r'F:\codex\WechatVideo'); sys.path.insert(0,str(w/'_kit')); from setup_workspace import env
e=env();e['WW_MEDIA_ROOT']=str(w/'_kit/materials'); py=w/'_kit/runtime/python/python.exe'; script=Path(r'F:\codex\.agents\skills\wanwuhui-science-video\scripts'); ep=w/'work/four-accounts-2025-2026/staging/analysis-2247484048-1'
for action in ('record','prepare','music'):
 subprocess.run([str(py),'-B',str(script/'audio.py'),action,str(ep)],env=e,check=True)
