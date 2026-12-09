from pathlib import Path
import json
import sys
import wave
import numpy as np
import sherpa_onnx as sherpa

base = Path.cwd()
assets = base / 'work/revision-tools/kokoro-int8-multi-lang-v1_1'
out = base / 'work/revision-build/voice-clips'
out.mkdir(exist_ok=True)
m = sherpa.OfflineTtsKokoroModelConfig(
    model=str(assets/'model.int8.onnx'),voices=str(assets/'voices.bin'),
    tokens=str(assets/'tokens.txt'),lexicon=str(assets/'lexicon-zh.txt'),
    data_dir=str(assets/'espeak-ng-data'),dict_dir=str(assets/'dict'),lang='zh')
model = sherpa.OfflineTtsModelConfig(kokoro=m,num_threads=3,provider='cpu')
cfg=sherpa.OfflineTtsConfig(model=model,max_num_sentences=1,silence_scale=.88)
tts=sherpa.OfflineTts(cfg)
def make(text, speaker, pace, name):
    result=tts.generate(text,sid=speaker,speed=pace)
    sr=result.sample_rate
    samples=np.asarray(result.samples,dtype=np.float32)
    if len(samples)<sr*.28 or np.abs(samples).max()<.025:
        raise ValueError(f'Empty/quiet speech for {name}')
    with wave.open(str(out/f'{name}.wav'),'wb') as wave_file:
        wave_file.setparams((1,2,sr,0,'NONE','not compressed'))
        wave_file.writeframes((np.clip(samples,-1,1)*32760).astype('<i2').tobytes())
    print(name, round(len(samples)/sr,2),flush=True)
if len(sys.argv)==1:
    for speaker in [59,3]:
        make('保健品在海外装个瓶，原产地就跟着变了吗？',speaker,1.03,'audition-'+str(speaker))
else:
    docs=json.loads((base/'work/revision-build/narrative.json').read_text(encoding='utf-8-sig'))
    for sc in docs:
        for j,u in enumerate(sc['lines'],1):
            make(u['spoken'],int(sys.argv[1]),u['pace'],sc['id']+'-'+str(j))


