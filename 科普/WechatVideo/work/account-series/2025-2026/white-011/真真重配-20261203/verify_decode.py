from pathlib import Path
import numpy as np,json,hashlib
from scipy.io import wavfile
p=Path(__file__).parent
r,y=wavfile.read(p/'成片解码音频.wav');_,v=wavfile.read(p/'纯人声48k.wav');_,m=wavfile.read(p/'music.wav')
y=y.astype(float)/32768;v=v.astype(float)/32768;m=m.astype(float)/32768
n=min(len(y),len(v)); y=y[:n];v=v[:n];m=np.tile(m,(int(np.ceil(n/len(m))),1))[:n]
X=np.stack((v.reshape(-1),m.reshape(-1)),axis=1); Y=y.reshape(-1); a=np.linalg.lstsq(X,Y,rcond=None)[0]; pred=X@a
res={'voiceCoefficient':float(a[0]),'musicCoefficient':float(a[1]),'correlationDecodedMix':float(np.corrcoef(Y,pred)[0,1]),'decodedRelativeVoiceRMSdB':float(20*np.log10(np.sqrt(np.mean(Y*Y))/np.sqrt(np.mean((X[:,0]*a[0])**2)))),'musicRelativeVoiceRMSdB':float(20*np.log10(np.sqrt(np.mean((X[:,1]*a[1])**2))/np.sqrt(np.mean((X[:,0]*a[0])**2)))), 'sha256':{q.name:hashlib.sha256(q.read_bytes()).hexdigest() for q in (p/'031-真真重配.mp4',p/'narration.wav',p/'music.wav',p/'plan.json')}}
(p/'解码混音对照.json').write_text(json.dumps(res,ensure_ascii=False,indent=2),encoding='utf8');print(json.dumps(res,ensure_ascii=False,indent=2))


wavfile.write(p/'解码拟合人声.wav',r,np.round(np.clip(v*a[0],-.999,.999)*32767).astype(np.int16))
wavfile.write(p/'解码拟合配乐.wav',r,np.round(np.clip(m*a[1],-.999,.999)*32767).astype(np.int16))
