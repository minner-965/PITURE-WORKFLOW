import sys,json,subprocess,wave,numpy as np,sherpa_onnx as so
from pathlib import Path
from faster_whisper import WhisperModel
base=Path(r'F:\codex\矩阵制片\内容生产数据\工厂音色训练\20261202-杨平新录\素材核查');out=base/'原生音色备选';version=sys.argv[1];d=out/version; tmp=Path('C:/Temp/yangping-training');ff=r'F:\codex\矩阵制片\程序\MixCut\bin\ffmpeg.exe';kit=Path(r'F:\codex\万物荟\WWHP\tools')
def decode(p,name):
 dest=tmp/name;subprocess.run([ff,'-y','-v','error','-i',str(p),'-ar','16000','-ac','1','-c:a','pcm_s16le',str(dest)],check=True,creationflags=subprocess.CREATE_NO_WINDOW)
 with wave.open(str(dest)) as w:return np.frombuffer(w.readframes(w.getnframes()),'<i2').astype('float32')/32768
cfg=so.SpeakerEmbeddingExtractorConfig(model=str(kit/'speaker-check/3dspeaker_speech_campplus_sv_zh-cn_16k-common.onnx'),num_threads=4,provider='cpu');ex=so.SpeakerEmbeddingExtractor(cfg)
def emb(x):
 s=ex.create_stream();s.accept_waveform(16000,x);s.input_finished();v=np.array(ex.compute(s));return v/np.linalg.norm(v)
files={'short':base/'留出/标准录音12-留出.wav','long01':base/'留出/长录-留出-01.wav','long03':base/'留出/长录-留出-03.wav','zhen':Path(r'F:\codex\万物荟\WWHP\voices\db-ref\5f44ffc0.wav')};refs={k:emb(decode(p,'ref-'+k+'.wav')) for k,p in files.items()}
rec=so.OfflineRecognizer.from_sense_voice(model=str(kit/'sensevoice/model.int8.onnx'),tokens=str(kit/'sensevoice/tokens.txt'),num_threads=4,language='zh',use_itn=True);snap=Path(r'F:\codex\WHFactory\voice-assets\local\OmniVoice\hf_cache\models--deepdml--faster-whisper-large-v3-turbo-ct2\snapshots'); model=WhisperModel(str(next(p for p in snap.iterdir() if (p/'model.bin').exists())),device='cpu',compute_type='int8',cpu_threads=4,local_files_only=True)
result={}
for name,seed in [('02',42),('06',43)]:
 x=decode(d/f'{name}-seed{seed}.wav',version+'-'+name+'.wav');s=rec.create_stream();s.accept_waveform(16000,x);rec.decode_stream(s);z,_=model.transcribe(x,language='zh',beam_size=1,condition_on_previous_text=False);v=emb(x);r={'sensevoice':s.result.text,'whisper':''.join(a.text for a in z).strip(),'similarity_cosine':{k:round(float(np.dot(v,e)),4) for k,e in refs.items()}};result[name]=r;print(version,name,json.dumps(r,ensure_ascii=False),flush=True)
(d/'audit.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
