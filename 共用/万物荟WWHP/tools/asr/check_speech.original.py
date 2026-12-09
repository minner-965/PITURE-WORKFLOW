from pathlib import Path
import json
import sys
from math import gcd
import numpy as np
import sherpa_onnx as sh
from scipy.io import wavfile
from scipy.signal import resample_poly

models = Path(__file__).resolve().parents[2] / 'revision-tools'
folder = next(models.glob('sherpa-onnx-sense-voice*'))
asr = sh.OfflineRecognizer.from_sense_voice(str(folder/'model.int8.onnx'),str(folder/'tokens.txt'),num_threads=2,language='zh')
for arg in sys.argv[1:]:
    path = Path(arg)
    sr, data = wavfile.read(path)
    if np.issubdtype(data.dtype, np.integer):
        data = data.astype(np.float32) / (2 ** (data.dtype.itemsize * 8 - 1))
    if data.ndim == 2:
        data = data.mean(axis=1)
    stream = asr.create_stream()
    div = gcd(sr,16000)
    stream.accept_waveform(16000, resample_poly(data,16000//div,sr//div).astype(np.float32))
    asr.decode_stream(stream)
    r = stream.result
    result = dict(text=r.text, tokens=list(r.tokens), timestamps=list(r.timestamps), duration=round(len(data)/sr,3))
    path.with_suffix('.asr.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),'utf8')
    print(path.name, result['duration'], result['text'], flush=True)
