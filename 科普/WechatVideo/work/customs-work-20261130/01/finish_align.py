from pathlib import Path
import subprocess,sys
p=Path(__file__).resolve().parent;w=Path(r'F:\codex\WechatVideo');sys.path.insert(0,str(w/'_kit'));from setup_workspace import env
e=env();py=w/'_kit/runtime/python/python.exe'
for args in [[py,r'F:\codex\.agents\skills\wanwuhui-science-video\scripts\finish.py',p],[py,r'F:\codex\矩阵制片\delivery.py','single',p]]:subprocess.run([str(x) for x in args],env=e,check=True)
