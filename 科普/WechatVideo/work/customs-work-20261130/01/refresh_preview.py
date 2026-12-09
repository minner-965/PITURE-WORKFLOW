from pathlib import Path
import subprocess,sys
p=Path(__file__).resolve().parent;w=Path(r'F:\codex\WechatVideo');sys.path.insert(0,str(w/'_kit'));from setup_workspace import env
e=env();e['WW_MEDIA_ROOT']=str(w/'_kit/materials');subprocess.run([str(w/'_kit/runtime/python/python.exe'),r'F:\codex\.agents\skills\wanwuhui-science-video\scripts\layout.py',str(p),'--gsap',str(w/'work/wx-video/assets/gsap.min.js')],env=e,check=True)
