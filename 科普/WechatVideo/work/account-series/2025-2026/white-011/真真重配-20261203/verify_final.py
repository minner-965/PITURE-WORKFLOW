from pathlib import Path
import numpy as np,json,hashlib
from scipy.io import wavfile
p=Path(__file__).parent
r,y=wavfile.read(p/'最终解码音频.wav');_,v=wavfile.read(p/'audio-master/voice-master.wav');_,m=wavfile.read(p/'audio-master/music-master.wav')
def f(a): return a.astype('float64')/(32768 if a.dtype==np.int16 else 2147483648 if a.dtype==np.int32 else 1)
y,v,m=map(f,(y,v,m));v=np.repeat(v[:,None],2,axis=1) if v.ndim==1 else v;m=np.repeat(m[:,None],2,axis=1) if m.ndim==1 else m;n=min(len(y),len(v),len(m));y,v,m=y[:n],v[:n],m[:n]; x=np.stack((v.reshape(-1),m.reshape(-1)),axis=1); z=y.reshape(-1);a=np.linalg.lstsq(x,z,rcond=None)[0]; pred=x@a
sysroot=Path('F:/codex/WHFactory/project/work/wanwuhui_1125');import sys;sys.path.insert(0,str(sysroot));from promo.foreground import foreground_curve
_,dry=wavfile.read(p/'纯人声48k.wav');d=f(dry).mean(axis=1)[:n];active=foreground_curve(np.pad(d,(0,(-len(d))%480)))[:n]>.65
rms=lambda t:np.sqrt(np.mean(t*t)); margin=20*np.log10(rms(v[active]*a[0])/rms(m[active]*a[1]));out={'decoded_correlation_with_master_stems':float(np.corrcoef(z,pred)[0,1]),'voice_gain_fit':float(a[0]),'music_gain_fit':float(a[1]),'speaking_window_margin_db':float(margin),'active_definition':'foreground_curve(narration)>0.65; 10ms','sha256':hashlib.sha256((p/'031-真真重配-说话窗口混音.mp4').read_bytes()).hexdigest()};(p/'最终解码混音验证.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8');print(out)

