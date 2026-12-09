from pathlib import Path
from scipy.io import wavfile
import numpy as np
import sherpa_onnx as sh

ep = Path(__file__).resolve().parent
modeldir = ep.parents[2] / 'revision-tools' / 'vits-melo-tts-zh_en'
model = sh.OfflineTtsVitsModelConfig(model=str(modeldir/'model.onnx'), lexicon=str(modeldir/'lexicon.txt'),
    tokens=str(modeldir/'tokens.txt'), dict_dir=str(modeldir/'dict'))
tts = sh.OfflineTts(sh.OfflineTtsConfig(model=sh.OfflineTtsModelConfig(vits=model,num_threads=2,provider='cpu')))
spoken = (ep/'source-lines.txt').read_text('utf8').splitlines()[0]
audio = tts.generate(spoken, sid=0, speed=1.025)
wavfile.write(ep/'old-sample.wav', audio.sample_rate, np.asarray(audio.samples,dtype=np.float32))
