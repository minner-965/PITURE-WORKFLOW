from pathlib import Path
import subprocess
import sys
import time

folder=Path(sys.argv[1]).resolve()
tools=Path(__file__).resolve().parent
deadline=time.monotonic()+7200
if not (folder/'plan.json').is_file():
    sys.exit('项目缺少 plan.json，不能使用旧配音')
sys.path.insert(0,str(tools.parent/'2025-2026'))
from voice_profile import voice_directory
from run_batch import voice_ready
dry=voice_directory(folder)
manifests=[dry/'voice-manifest.json']
while not any(p.exists() for p in manifests) and time.monotonic()<deadline:
    time.sleep(5)
if not any(p.exists() for p in manifests) or not voice_ready(folder):
    sys.exit('共享音色录音缺失、已过期或与当前文案不符')
expected=len((folder/'source-lines.txt').read_text('utf8').splitlines())
paths=[dry/f'line_{i+1}.wav' for i in range(expected)]
if not all(x.is_file() for x in paths):
    sys.exit('Speech batch is missing a scene')
if (folder/'plan.json').is_file():
    from voice_tempo import prepare
    paths=prepare(folder,paths)
todo=[str(p) for p in paths if not p.with_suffix('.asr.json').exists()]
if todo:
    subprocess.run([sys.executable,str(tools/'check_speech.py'),*todo],check=True)
subprocess.run([sys.executable,str(folder/'build.py')],check=True)
subprocess.run([sys.executable,str(tools/'001/typefaces.py'),str(folder)],check=True)
