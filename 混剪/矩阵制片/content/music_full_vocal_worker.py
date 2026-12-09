"""Poll completed local separations and measure every ten-second vocal window."""
from runtime_paths import path as runtime_path
import os,sys,time,json,types,subprocess,hashlib,re,tempfile
from pathlib import Path
import numpy as np
from scipy import signal
from transformers import ClapFeatureExtractor
from runtime_root import runtime_root
ROOT=Path(str(runtime_path('workspace'))); AUDIT=Path(os.environ.get('MIXCUT_DEMUCS_AUDIT',str(runtime_root()/'内容生产数据'/'配乐库'/'全曲分轨')))
OUT=Path(os.environ.get('MIXCUT_MUSIC_FULL_REVIEW',str(runtime_root()/'内容生产数据'/'配乐库'/'全曲人声复核.json')))
FF=ROOT/'矩阵制片/程序/MixCut/bin/ffmpeg.exe'; WHISPER=ROOT/'矩阵制片/程序/MixCut/bin/whisper-cli.exe'; MODEL=runtime_root()/'models'/'whisper-model.bin'
sys.path.insert(0,str(ROOT/'WHFactory/project/work/wanwuhui_1125/promo'))
sys.modules['factory_locations']=types.SimpleNamespace(BUNDLE=ROOT/'WHFactory')
import audition

def decode(path):
 y=np.frombuffer(subprocess.check_output([str(FF),'-v','error','-i',str(path),'-ac','1','-ar','48000','-f','f32le','-']),'<f4').astype(np.float64)
 if not np.isfinite(y).all(): raise ValueError('音频解码产生非有限样本，须重做分离')
 return y

def pitch_stability(y):
 y=signal.resample_poly(y,1,6); pitches=[]
 for p in range(0,len(y)-2048,1024):
  x=y[p:p+2048].astype(np.float64); peak=float(np.max(np.abs(x)))
  if not np.isfinite(peak) or peak<1e-8:continue
  x=x/peak; power=float(np.dot(x,x))
  if power<1e-5:continue
  corr=signal.correlate(x,x,mode='full',method='fft')[2047:]; lo,hi=27,120
  lag=int(np.argmax(corr[lo:hi])+lo)
  if corr[lag]/max(corr[0],1e-12)>.35:pitches.append(8000/lag)
 if len(pitches)<2:return 0.0
 changes=np.abs(np.diff(np.log2(pitches)))*12
 return round(float(np.mean(changes<2)),3)

def asr(path,work):
 result=work/'asr'
 run=subprocess.run([str(WHISPER),'-m',str(MODEL),'-f',str(path),'-l','auto','-t','4','-ng','-ojf','-of',str(result)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 if run.returncode or not result.with_suffix('.json').exists():return {'error':'ASR failed'}
 data=json.loads(result.with_suffix('.json').read_text('utf8'))
 return {'language':data.get('result',{}).get('language'),'segments':data.get('transcription',[])}

def classify(windows,transcript,audioset=None):
 """Classify measured evidence; marginal and conflicting cases remain pending."""
 segments=transcript.get('segments',[]); matches=[]
 for w in windows:
  texts=[]
  for s in segments:
   o=s.get('offsets',{}); a=o.get('from',0)/1000; b=o.get('to',0)/1000
   text=str(s.get('text','')).strip()
   if a<w['end_seconds'] and b>w['start_seconds'] and len(re.sub(r'[^\w\u4e00-\u9fff]','',text))>=3:texts.append(text)
  if texts and w['vocal_original_rms_ratio']>=.08 and w['pitch_stability']>=.5 and w['clap_singing']>=w['clap_instrumental']+3 and w['clap_singing']>=w['clap_speech']:
   matches.append(dict(w,evidence='CLAP唱歌高于乐器和讲话、音高连续且ASR在同窗识别歌词候选：'+' / '.join(texts)))
 if len(matches)>=2 and len({x['evidence'] for x in matches})>=2:
  ast_windows=(audioset or {}).get('windows',[])
  supported=[]
  for w in matches:
   scores=[max(a.get('tags',{}).get(k,0) for k in ('Singing','Male singing','Female singing','Child singing','Choir')) for a in ast_windows if a.get('start',0)<w['end_seconds'] and a.get('end',0)>w['start_seconds']]
   if scores and max(scores)>=.3:supported.append(dict(w,evidence=w['evidence']+f'；AudioSet唱歌={max(scores):.3f}'))
  if len(supported)>=2:return '确认唱歌',supported,'多窗CLAP、ASR与AudioSet唱歌证据一致；仍可人工复核分轨'
 # Wordless singing: demand three adjacent windows of stronger independent evidence.
 ast_windows=(audioset or {}).get('windows',[]); wordless=[]
 for w in windows:
  scores=[max(a.get('tags',{}).get(k,0) for k in ('Singing','Male singing','Female singing','Child singing','Choir')) for a in ast_windows if a.get('start',0)<w['end_seconds'] and a.get('end',0)>w['start_seconds']]
  ast_score=max(scores,default=0)
  if w['vocal_original_rms_ratio']>=.12 and w['pitch_stability']>=.65 and w['clap_singing']>=w['clap_instrumental']+5 and w['clap_singing']>=w['clap_speech']+3 and ast_score>=.6:
   wordless.append(dict(w,evidence=f'无词歌声候选：CLAP唱歌超过乐器及讲话，AudioSet唱歌 {ast_score:.3f}；分轨能量及音高连续达阈值'))
 for i in range(len(wordless)-2):
  seq=wordless[i:i+3]
  if all(b['start_seconds']-a['end_seconds']<=.1 for a,b in zip(seq,seq[1:])):
   return '确认唱歌',seq,'连续三窗两个模型、音高及分轨能量均支持无词演唱；不依赖ASR歌词'
 if not windows or 'error' in transcript:return '待核',[],'分轨或 ASR 失败'
 ratio=float(np.median([w['vocal_original_rms_ratio'] for w in windows])); strong=sum(w['clap_singing']>w['clap_instrumental'] for w in windows)
 if ratio<.03 and max(w['vocal_original_rms_ratio'] for w in windows)<.05:return '全曲复核未确认唱歌',[],'全曲分轨能量很低，单窗最高低于原曲 RMS 5%；低能量 ASR 重复文本不足以确认唱歌'
 if not strong and not any(len(re.sub(r'[^\w\u4e00-\u9fff]','',str(s.get('text',''))))>=3 for s in segments):return '疑似乐器串音',[],'乐器分数占优，未识别有效歌词；须复听边界情况'
 return '待核',[],'唱歌、乐器与识别结果不满足多窗一致条件'

def main():
 audition.PROMPTS['speech']=['A person speaking clearly with words, a voice talking.']
 refs=audition.text_vectors(); net=audition.session(audition.MODELS/'onnx/audio_model_quantized.onnx',3); proc=ClapFeatureExtractor.from_pretrained(str(audition.MODELS),local_files_only=True)
 OUT.parent.mkdir(parents=True,exist_ok=True)
 while True:
  try: existing=json.loads(OUT.read_text('utf8'))
  except (OSError,ValueError):existing={'tracks':[]}
  rows={x['sha256']:x for x in existing.get('tracks',[])}
  for done in sorted(AUDIT.glob('*/done.json')):
   info=json.loads(done.read_text('utf8')); sha=info['sha256']; folder=done.parent
   if sha in rows:continue
   try:
    original=decode(Path(info['source'])); vocals=decode(folder/'target_3_vocals.wav'); windows=[]
    for start in range(0,len(vocals),480000):
     segment=vocals[start:start+480000]; source=original[start:start+len(segment)]
     if len(segment)<24000:continue
     rms=lambda x:float(np.sqrt(np.mean(np.square(x,dtype=np.float64))))
     feats=proc(segment,sampling_rate=48000,return_tensors='np')['input_features'].astype('float32')
     vec=audition.unit(net.run(None,{'input_features':feats})[0])[0]; scores=audition.score_vectors(vec,refs)
     windows.append({'start_seconds':start/48000,'end_seconds':(start+len(segment))/48000,'vocal_original_rms_ratio':round(rms(segment)/max(rms(source),1e-9),4),'pitch_stability':pitch_stability(segment),'clap_singing':scores['singing'],'clap_speech':scores['speech'],'clap_instrumental':scores['instrumental']})
    ast_path=Path(os.environ.get('MIXCUT_AUDIOSET_REVIEW',str(runtime_root()/'内容生产数据/配乐库/AudioSet独立复核.json')))
    try: ast=json.loads(ast_path.read_text('utf8')).get('tracks',{}).get(sha)
    except (OSError,ValueError):ast=None
    ast_high=max((max(a.get('tags',{}).get(k,0) for k in ('Singing','Male singing','Female singing','Child singing','Choir')) for a in (ast or {}).get('windows',[])),default=0)
    # Low energy and no independent singing cue cannot support a positive result;
    # avoid running a large ASR model on silence, where hallucinations are common.
    candidates=sum(w['vocal_original_rms_ratio']>=.08 and w['pitch_stability']>=.5 and w['clap_singing']>=w['clap_instrumental']+3 and w['clap_singing']>=w['clap_speech'] for w in windows)
    skip=bool(ast) and ast_high<.15 and candidates<2
    if skip:transcript={'segments':[],'skipped':'全窗无充分唱歌证据且AudioSet唱歌最高低于0.15；未对低能量泄漏运行ASR'}
    else:
     with tempfile.TemporaryDirectory() as temp:
      work=Path(temp); wav=work/'vocal.wav'
      subprocess.run([str(FF),'-v','error','-y','-i',str(folder/'target_3_vocals.wav'),'-ac','1','-ar','16000',str(wav)],check=True)
      transcript=asr(wav,work)
    status,confirmed,reason=classify(windows,transcript,ast)
    row={'sha256':sha,'file':info['source'],'status':status,'reason':reason,'windows':confirmed if status=='确认唱歌' else windows,'all_windows':windows,'asr':transcript,'separated_vocals':str(folder/'target_3_vocals.wav'),'audioset_source':str(ast_path) if ast else None,'audioset_windows':len(ast.get('windows',[])) if ast else 0}
    from music_manual_review import apply_manual_review
    rows[sha]=apply_manual_review(row)
    tmp=OUT.with_suffix('.tmp');tmp.write_text(json.dumps({'tracks':list(rows.values())},ensure_ascii=False,indent=2),encoding='utf8');os.replace(tmp,OUT)
   except Exception as exc:
    (folder/'vocal_review_error.txt').write_text(repr(exc),encoding='utf8')
  if os.environ.get('MIXCUT_VOCAL_ONCE')=='1':break
  time.sleep(30)
if __name__=='__main__':main()
