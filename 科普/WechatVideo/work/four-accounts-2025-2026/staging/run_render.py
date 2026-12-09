import sys,subprocess
from pathlib import Path
w=Path(r'F:\codex\WechatVideo'); sys.path.insert(0,str(w/'_kit')); from setup_workspace import env
e=env();e['WW_MEDIA_ROOT']=str(w/'_kit/materials'); py=w/'_kit/runtime/python/python.exe'; script=Path(r'F:\codex\.agents\skills\wanwuhui-science-video\scripts'); ep=w/'work/four-accounts-2025-2026/staging/analysis-2247484048-1'
def run(*args): subprocess.run([str(a) for a in args],env=e,check=True)
run(py,'-B',script/'layout.py',ep,'--gsap',w/'work/wx-video/assets/gsap.min.js')
run(py,'-B',ep.parent/'custom_layout.py')
run(w/'_kit/runtime/native/powershell/pwsh.exe','-NoProfile','-File',w/'work/hyperframes-tools/hyperframes.ps1','render',ep/'film','--quality','delivery','--sdr','--workers','2','-o',ep/'picture.mp4')
run(py,'-B',script/'finish.py',ep)
