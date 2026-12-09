from pathlib import Path
import re,shutil,subprocess,sys
import numpy as np
from scipy.io import wavfile
from scipy import signal
import sherpa_onnx as sh
root=Path(__file__).resolve().parent
work=root.parent
dest=root/'origin'
shutil.copytree(work/'wx-redesign',dest,dirs_exist_ok=True,ignore=shutil.ignore_patterns('.hyperframes'))
for path in (dest/'compositions').glob('*.html'):
    s=path.read_text(encoding='utf8')
    s=s.replace('　　画面为生成示意图','').replace('保税物流中心（B型）示意','保税物流中心（B型）').replace('境外灌装场景示意','境外灌装')
    path.write_text(s,encoding='utf8')
m=work/'revision-tools/vits-melo-tts-zh_en'
cfg=sh.OfflineTtsVitsModelConfig(model=str(m/'model.onnx'),lexicon=str(m/'lexicon.txt'),tokens=str(m/'tokens.txt'),dict_dir=str(m/'dict'))
tts=sh.OfflineTts(sh.OfflineTtsConfig(model=sh.OfflineTtsModelConfig(vits=cfg,num_threads=3),max_num_sentences=1))
ff=str(work/'hyperframes-tools/ffmpeg/bin/ffmpeg.exe')
def sec(tc):
    h,m,s=tc.replace(',','.').split(':')
    return int(h)*3600+int(m)*60+float(s)
sr=48000
track=np.zeros(round(52.033333*sr),dtype='float32')
for s,e,line in re.findall(r'(\d+:\d+:\d+,\d+) --> (\d+:\d+:\d+,\d+)\s*\n([^\n]+)',(dest/'中文字幕.srt').read_text(encoding='utf-8-sig')):
    out=tts.generate(line.strip(),sid=0,speed=1.01)
    x=np.asarray(out.samples,dtype='float32')
    idx=np.nonzero(np.abs(x)>.008)[0]; x=x[max(0,idx[0]-400):idx[-1]+800]
    start=round(sec(s)*sr);target=round(sec(e)*sr)-start
    rate=max(.88,len(x)/out.sample_rate/(target/sr))
    y=np.frombuffer(subprocess.check_output([ff,'-v','error','-f','f32le','-ar',str(out.sample_rate),'-ac','1','-i','pipe:0','-af',f'atempo={rate},highpass=f=65','-ar',str(sr),'-f','f32le','pipe:1'],input=x.tobytes()),dtype='float32')[:target].copy()
    edge=min(540,len(y)//2);y[:edge]*=np.linspace(0,1,edge);y[-edge:]*=np.linspace(1,0,edge);track[start:start+len(y)]=y
track*=.86/np.max(np.abs(track))
wavfile.write(str(dest/'assets/audio/narration.wav'),sr,(track*32767).astype('int16'))
