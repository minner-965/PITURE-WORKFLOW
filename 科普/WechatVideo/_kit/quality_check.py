"""Exercise the restored tools in an isolated folder without advancing the production queue."""
from difflib import SequenceMatcher
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import time

from setup_workspace import KIT,ROOT,SCOPE,env,read,save

RUNTIME=KIT/'runtime';PY=RUNTIME/'python/python.exe'
NODE=RUNTIME/'node/bin/node.exe';PS=RUNTIME/'native/powershell/pwsh.exe'
FF=ROOT/'work/hyperframes-tools/ffmpeg/bin/ffmpeg.exe'
PROBE=FF.with_name('ffprobe.exe')
HYPER=ROOT/'work/hyperframes-tools/hyperframes.ps1'
QA=KIT/'qa'

def run(args, log, timeout=300):
    with log.open('wb') as output:
        result=subprocess.run([str(x) for x in args],env=env(),cwd=ROOT,stdout=output,stderr=subprocess.STDOUT,timeout=timeout)
    if result.returncode:
        raise RuntimeError(f'{log.name} 失败，详见 {log}\n'+log.read_text('utf-8-sig',errors='replace')[-600:])

def media(path):
    command=[str(PROBE),'-v','error','-show_streams','-show_format','-of','json',str(path)]
    return json.loads(subprocess.check_output(command,env=env()))

def validate():
    from run_batch import checked
    import sys
    sys.path.insert(0,str(SCOPE))
    from voice_profile import signature
    signature()
    for path in [PY,NODE,PS,FF,PROBE,KIT/'apps/Chrome/chrome.exe',KIT/'apps/Weixin/Weixin.exe',
                 ROOT/'work/revision-tools/local-editor/runtime/llama-server.exe',
                 ROOT/'work/revision-tools/local-editor/vision/Qwen3VL-2B-Instruct-Q4_K_M.gguf',
                 ROOT/'work/revision-tools/local-editor/vision/mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf']:
        if not path.is_file():raise FileNotFoundError(path)
    q=read(SCOPE/'公众号制作队列.json');good=[]
    for name,b in q.items():
        for row in b['文章']:
            if row.get('成片'):
                tag=('white' if name=='跨境白皮书' else 'inspection')+f"-{row['序号']:03}"
                if not checked(SCOPE/tag):raise ValueError('验收断点不符 '+tag)
                good.append(tag)
    print('工具与当前启用的音色登记一致，保留成片验收通过',len(good),flush=True)
    return good

def test_voice():
    voice=QA/'voice'
    voice.mkdir(exist_ok=True)
    text='先确认收货日，再排打样时间。'
    (voice/'source-lines.txt').write_text(text+'\n','utf8')
    save(voice/'plan.json',{'source':'migration-voice-test'})
    from voice_profile import voice_directory,selected_voice
    wav=voice_directory(voice)/'line_1.wav'
    # This recording belongs only to the migration test. Always verify a fresh inference.
    if wav.is_file():wav.unlink()
    run([PY,'-u',SCOPE/'voicestudio_batch.py',voice],QA/'voice.log',1200)
    run([PY,SCOPE.parent/'chronicle/check_speech.py',wav],QA/'asr.log',180)
    man=read(wav.parent/'voice-manifest.json');asr=read(wav.with_suffix('.asr.json'))
    syllables=re.sub(r'[，。]','',text)
    similarity=SequenceMatcher(None,syllables,asr['text']).ratio()
    from voice_profile import signature
    if man.get('provider')!='cosyvoice-cli' or man.get('voice')!=selected_voice(voice) or man.get('signature')!=signature(ep=voice) or similarity<.70:
        raise ValueError(f'新生成的读音有待检查 {asr["text"]}')
    return dict(model=man['model'],role=man['voice'],identity=man['identity'],source=text,
                recognized=asr['text'],seconds=asr['duration'],wav=str(wav)),wav

def test_remotion(wav):
    from production import align,create_score,mix_voice_forward
    target=QA/'remotion';assets=target/'film/assets';assets.mkdir(parents=True,exist_ok=True)
    seconds=float(media(wav)['format']['duration']);frames=round(seconds*30)
    music=target/'music.wav'
    create_score(ROOT/'work',music,frames/30,'dashboard-pulse')
    mixed=mix_voice_forward(target,FF,wav,music,frames/30)
    phrases=['先确认收货日','再排打样时间']
    char_times=align(phrases,read(wav.with_suffix('.asr.json')))
    split=min(frames-1,max(1,round(float(char_times[len(phrases[0])])*30)))
    captions=[dict(start=a,end=b,classes='caption',body=words) for a,b,words in
              [(0,split,phrases[0]),(split,frames,phrases[1])]]
    spec=dict(frames=frames,look='迁移验收',css='section{position:absolute;inset:0;background:#16252d;color:white;padding:15%;font:70px sans-serif}.caption{position:absolute;left:10%;bottom:18%;color:white;font:55px sans-serif}',
              shots=[dict(start=0,end=frames,emphasis=0,classes='proof',body='<p>礼盒打样排期</p>')],captions=captions)
    save(target/'render-spec.json',spec);f=QA/'Remotion-科普配音验收.mp4'
    run([NODE,SCOPE.parent/'remotion-studio/render.cjs',target,f],QA/'remotion.log',420)
    data=media(f);v=next(s for s in data['streams'] if s['codec_type']=='video')
    if (v['width'],v['height'],int(v['nb_frames']))!=(1080,1920,frames) or not any(s['codec_type']=='audio' for s in data['streams']):
        raise ValueError('Remotion 竖屏或配音导出不符')
    return dict(frames=frames,width=v['width'],height=v['height'],audio=True,captions=len(captions),mixLevels=mixed['mixLevels'])

def test_hyperframes():
    import numpy as np
    ep=SCOPE/'inspection-024'; ref=Path(read(ep/'delivery.json')['file'])
    target=QA/'hyperframes';target.mkdir(exist_ok=True)
    shutil.copy2(ep/'film/index.html',target/'index.html')
    settings=ep/'film/hyperframes.json'
    if settings.is_file():shutil.copy2(settings,target/settings.name)
    shutil.copytree(ep/'film/assets',target/'assets',dirs_exist_ok=True)
    # The retired voice stems were deleted by request. Use the verified original movie's mixed audio for replay.
    run([FF,'-v','error','-y','-i',ref,'-map','0:a:0','-c:a','pcm_s16le','-ar','48000',target/'assets/mix.wav'],QA/'reference-audio.log')
    out=QA/'HyperFrames-032复现验收.mp4'
    run([PS,'-NoProfile','-File',HYPER,'render',target,'--quality','delivery','--sdr','--workers','2','-o',out],QA/'hyperframes.log',1000)
    ref_info,out_info=media(ref),media(out)
    def video(info):return next(s for s in info['streams'] if s['codec_type']=='video')
    fields=('width','height','avg_frame_rate','nb_frames')
    if [video(ref_info)[k] for k in fields]!=[video(out_info)[k] for k in fields]:raise ValueError('032 画幅、帧数或帧率有差异')
    stats=[]
    for at in (.1,.37,1.5,1.93,4,10.73,12.9,14.5,15.8,19.1,24.8,29.5):
        def frame(p):
            data=subprocess.check_output([str(FF),'-v','error','-threads','2','-ss',str(at),'-i',str(p),'-frames:v','1','-vf','scale=270:480','-pix_fmt','rgb24','-f','rawvideo','-'],env=env())
            return np.frombuffer(data,dtype=np.uint8).astype('float32')
        diff=frame(ref)-frame(out)
        stats.append(dict(at=at,meanAbs=round(float(np.abs(diff).mean()),4)))
    def audio(p):
        data=subprocess.check_output([str(FF),'-v','error','-i',str(p),'-vn','-ac','1','-ar','16000','-f','f32le','-'],env=env())
        return np.frombuffer(data,dtype='<f4')
    a,b=audio(ref),audio(out);n=min(len(a),len(b));corr=float(np.corrcoef(a[:n],b[:n])[0,1])
    if corr<.985 or max(s['meanAbs'] for s in stats)>4:raise ValueError(f'032 回放对照存在差异 {corr:.4f} {stats}')
    return dict(seconds=float(out_info['format']['duration']),frames=int(video(out_info)['nb_frames']),
                meanAbsRGB=stats,audioCorrelation=round(corr,6))

def smoke():
    QA.mkdir(parents=True,exist_ok=True)
    os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',HF_STATIC_DEDUP='false')
    def version(command):
        return subprocess.check_output([str(x) for x in command],env=env(),stderr=subprocess.STDOUT).decode('utf8',errors='replace').splitlines()[0]
    result={'workspace':str(ROOT),'checked':validate(),'versions':{'python':version([PY,'--version']),
            'node':version([NODE,'--version']),'ffmpeg':version([FF,'-version']),
            'hyperframes':read(ROOT/'work/hyperframes-tools/runtime/node_modules/hyperframes/package.json')['version'],
            'remotion':read(SCOPE.parent/'remotion-studio/node_modules/remotion/package.json')['version'],
            'voiceEngine':'cosyvoice-cli (WWHP 外部依赖)'}}
    for name,fn in [('voice',test_voice),('remotion',None),('hyperframes',test_hyperframes)]:
        print('正在实测',name,flush=True)
        if name=='voice':
            data,wav=fn()
        elif name=='remotion':
            data=test_remotion(wav)
        else:data=fn()
        result[name]=data;save(QA/'复现报告.json',result)
    print('复现通过',QA/'复现报告.json',flush=True)
