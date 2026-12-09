import sys,wave,numpy as np,sherpa_onnx
from pathlib import Path
m=Path(r'F:\codex\WechatVideo\work\revision-tools\sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17')
r=sherpa_onnx.OfflineRecognizer.from_sense_voice(model=str(m/'model.int8.onnx'),tokens=str(m/'tokens.txt'),num_threads=2,use_itn=False,language='zh')
with wave.open(sys.argv[1],'rb') as w: rate=w.getframerate(); data=np.frombuffer(w.readframes(w.getnframes()),dtype='<i2').astype(np.float32)/32768
s=r.create_stream(); s.accept_waveform(rate,data); r.decode_stream(s); print(s.result.text)
