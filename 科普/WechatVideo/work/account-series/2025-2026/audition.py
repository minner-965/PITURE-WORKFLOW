from pathlib import Path
import json
import subprocess
import sys
import numpy as np
from scipy.io import wavfile
import sherpa_onnx as sh
scope=Path(__file__).resolve().parent
work=scope.parents[1]
sys.path.insert(0,str(scope.parent/'chronicle'))
from production import gain,loudness
ep=scope/'white-001'
out=work.parent/'outputs'/'公众号系列'/'2025-2026'/'配音试听'
out.mkdir(parents=True,exist_ok=True)
directory=work/'revision-tools/vits-melo-tts-zh_en'
vits=sh.OfflineTtsVitsModelConfig(model=str(directory/'model.onnx'),tokens=str(directory/'tokens.txt'),lexicon=str(directory/'lexicon.txt'),dict_dir=str(directory/'dict'))
tts=sh.OfflineTts(sh.OfflineTtsConfig(model=sh.OfflineTtsModelConfig(vits=vits,num_threads=2,provider='cpu')))
sentence=(ep/'source-lines.txt').read_text('utf8').splitlines()[0]
generated=tts.generate(sentence,sid=0,speed=1.025)
old=ep/'audition-melo.wav'
wavfile.write(old,generated.sample_rate,np.asarray(generated.samples,dtype=np.float32))
ff=work/'hyperframes-tools/ffmpeg/bin/ffmpeg.exe'
inputs=[(old,'A-原女声-MeloTTS'),(ep/'dry/line_1.wav','B-新女声-Qwen3')]
target=-19.
# Match both clips at one integrated level, allowing room for either model's peaks.
for path,_ in inputs:
    st=loudness(ff,path)
    target=min(target,float(st['input_i'])-float(st['input_tp'])-2.)
levels={}
for path,name in inputs:
    dest=out/(name+'.mp3')
    change=gain(ff,path,target)
    subprocess.run([str(ff),'-v','error','-y','-i',str(path),'-af',f'volume={change:.3f}dB','-ar','48000','-c:a','libmp3lame','-b:a','160k',str(dest)],check=True)
    levels[name]=loudness(ff,dest)
(ep/'audition-levels.json').write_text(json.dumps(dict(text=sentence,levels=levels),ensure_ascii=False,indent=2),'utf8')
print(levels,flush=True)
