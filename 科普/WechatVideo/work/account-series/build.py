from pathlib import Path
import json, html, shutil, subprocess, wave
import numpy as np
from scipy import signal
from scipy.io import wavfile
import sherpa_onnx as sh

base=Path(__file__).resolve().parent
work=base.parent
release=work.parent/'outputs'/'公众号系列'
release.mkdir(exist_ok=True)
m=work/'revision-tools/vits-melo-tts-zh_en'
model=sh.OfflineTtsVitsModelConfig(model=str(m/'model.onnx'),lexicon=str(m/'lexicon.txt'),tokens=str(m/'tokens.txt'),dict_dir=str(m/'dict'))
tts=sh.OfflineTts(sh.OfflineTtsConfig(model=sh.OfflineTtsModelConfig(vits=model,num_threads=4,provider='cpu'),max_num_sentences=1))
ff=str(work/'hyperframes-tools/ffmpeg/bin/ffmpeg.exe')
def stamp(t):
    ms=round(t*1000)
    return f'00:{ms//60000:02}:{ms//1000%60:02},{ms%1000:03}'
for ep in json.loads((base/'episodes.json').read_text(encoding='utf8')):
    src=json.loads((base/(ep['seed']+'.json')).read_text(encoding='utf8'))
    dest=base/ep['id']
    dest.mkdir(exist_ok=True)
    account=src['feed']['account']; merchant=ep['id']=='merchant'
    voice=[]; chapters=[]; subtitles=[]; slides=[]; script=[]; t=0; ix=0
    for j,(a,b,k,n,pic) in enumerate(ep['scenes']):
        sentences=[v.strip() for v in __import__('re').findall(r'[^。！？；，]+[。！？；，]?',n) if v.strip()]
        # Synthesize each sentence with its full context, then align its two caption lines to the strongest nearby pause.
        audio=tts.generate(n.replace("〇","零"),sid=0,speed=1.025)
        sr=audio.sample_rate
        x=np.array(audio.samples,dtype='float32')
        active=np.nonzero(np.abs(x)>.008)[0]; assert len(active)
        x=x[max(0,active[0]-sr//25):min(len(x),active[-1]+sr//12)]
        x=signal.sosfilt(signal.butter(3,65,fs=sr,btype='highpass',output='sos'),x)
        edge=min(int(.012*sr),len(x)//2); x[:edge]*=np.linspace(0,1,edge); x[-edge:]*=np.linspace(1,0,edge)
        lead=.75 if j==0 else .18
        dur=np.ceil((lead+len(x)/sr+(.85 if j==5 else .35))*30)/30
        target=round((t+dur)*sr)-round(t*sr); buf=np.zeros(target,dtype='float32'); pos=round(lead*sr);buf[pos:pos+len(x)]=x;voice.append(buf)
        starts=[0]; lens=np.cumsum([len(v) for v in sentences])
        for length in lens[:-1]:
            center=round(len(x)*length/len(n)); radius=int(.25*sr); step=int(sr*.012); lower=max(starts[-1]+step,center-radius); upper=min(len(x)-step,center+radius)
            starts.append(min(range(lower,upper,step),key=lambda z:np.mean(x[z:z+step]**2)) if upper>lower else center)
        caps=[]
        for s1,s2,txt in zip(starts,starts[1:]+[len(x)],sentences):
            begin=t+lead+s1/sr;end=t+lead+s2/sr;ix+=1;subtitles.append(f'{ix}\n{stamp(begin)} --> {stamp(end)}\n{txt}\n')
            caps.append(f'<p id="cap{ix}" class="clip cap" data-start="{begin:.6f}" data-duration="{end-begin:.6f}" data-track-index="1">{txt}</p>')
        slides.append(f'<section id="s{j}" class="clip" data-start="{t:.6f}" data-duration="{dur:.6f}" data-track-index="0"><header>{ep["tag"]}<span>{j+1:02} / 06</span></header><div class="visual"><img src="{pic}.jpg"></div><div class="copy"><strong>{k}</strong><h1>{a}<br>{b}</h1></div><footer>{account}</footer></section>'+''.join(caps))
        script.append(f'tl.fromTo("#s{j} img",{{scale:1}},{{scale:1.075,duration:{dur},ease:"none"}},{t});')
        chapters.append((t,n));t+=dur
    total=t
    dry=np.concatenate(voice);dry*=.87/max(.001,np.max(np.abs(dry)));wavfile.write(str(dest/'voice.wav'),sr,(dry*32767).astype('int16'))
    subprocess.run([ff,'-loglevel','error','-y','-i',str(dest/'voice.wav'),'-stream_loop','-1','-i',str(work/'wx-redesign/assets/audio/score.wav'),'-filter_complex',f'[0:a]loudnorm=I=-16:TP=-2:LRA=8,aresample=48000,pan=stereo|c0=c0|c1=c0[v];[1:a]volume=0.66,afade=t=out:st={t-.85}:d=0.85[m];[v][m]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.93:latency=1[a]','-map','[a]','-t',str(t),'-ar','48000',str(dest/'mix.wav')],check=True)
    for pic in ['bottle','warehouse','filling']:shutil.copyfile(work/f'wx-redesign/assets/images/{pic}.jpg',dest/f'{pic}.jpg')
    shutil.copyfile(work/'wx-redesign/assets/gsap.min.js',dest/'gsap.min.js')
    shutil.copyfile(work/'wx-redesign/hyperframes.json',dest/'hyperframes.json')
    css='''*{box-sizing:border-box}html,body,main,section{margin:0;width:1080px;height:1920px;overflow:hidden}body{font-family:"Microsoft YaHei",sans-serif;color:#fff}main,section{position:absolute;inset:0}header,footer,.copy,.visual,.cap{position:absolute}header{top:72px;left:70px;right:70px;padding-bottom:28px;border-bottom:2px solid currentColor;font-size:35px;font-weight:700}header span{float:right;font-variant-numeric:tabular-nums}footer{bottom:70px;left:70px;font-size:30px}.visual{overflow:hidden}.visual img{width:100%;height:100%;object-fit:cover}.copy strong{display:inline-block;font-size:36px;letter-spacing:3px;padding-bottom:18px;border-bottom:5px solid currentColor}h1{font-size:89px;line-height:1.32;margin:27px 0 0;letter-spacing:-3px}.cap{z-index:5;top:1530px;left:66px;width:948px;height:180px;display:grid;align-content:center;margin:0;text-align:center;font-size:48px;font-weight:600;line-height:1.5;text-wrap:balance}'''
    if merchant:css+='section,body{background:#073f3c}.visual{top:208px;left:55px;width:970px;height:695px;border-radius:20px}.copy{top:965px;left:75px;right:65px}.copy strong{color:#cce986}footer{color:#bcdbce}'
    else:css+='section,body{background:#f6eedc;color:#242f42}.copy{text-align:center;top:230px;left:48px;right:48px}.copy strong{color:#a33d29}h1{font-family:SimSun,"Microsoft YaHei",serif;font-weight:bold}.visual{left:0;right:0;top:740px;height:695px;border-top:12px solid #ab422e}footer{color:#566069}'
    page=f'<!doctype html><html lang="zh-CN"><meta charset="utf-8"><script src="gsap.min.js"></script><style>{css}</style><main id="main" data-composition-id="main" data-width="1080" data-height="1920" data-duration="{t:.6f}" data-fps="30">{"".join(slides)}<audio id="mix" class="clip" src="mix.wav" data-start="0" data-duration="{t:.6f}" data-track-index="2"></audio></main><script>window.__timelines={{}};let tl=gsap.timeline({{paused:true}});{"".join(script)}window.__timelines.main=tl;</script></html>'
    (dest/'index.html').write_text(page,encoding='utf8')
    (release/(ep['title']+'.srt')).write_text('\n'.join(subtitles),encoding='utf-8-sig')
    if merchant:shutil.copyfile(dest/'voice.wav',release/'商家自查-本地女声干声.wav')
    print(ep['id'],t,flush=True)
