"""Align researched article narration and create the finished local audio mix."""
from difflib import SequenceMatcher
from fractions import Fraction
from math import ceil
from pathlib import Path
import json
import re
import subprocess
import tempfile
import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfilt, resample_poly
from arrange import create_score

def characters(s):
    return ''.join(re.findall(r'[\u3400-\u9fffA-Za-z0-9]',s))

def align(lines,result):
    ref=characters(''.join(lines))
    tokens=[(c,t) for token,t in zip(result['tokens'],result['timestamps']) for c in characters(token)]
    got=''.join(c for c,t in tokens)
    matched={a+j:tokens[b+j][1] for a,b,n in SequenceMatcher(None,ref,got,autojunk=False).get_matching_blocks() for j in range(n)}
    if len(matched) < len(ref)*.70:
        # A recognizer can spell a Mandarin phrase with different characters.
        # Accept those timestamps only when every syllable and tone agrees.
        if len(ref)==len(tokens) and re.fullmatch(r'[\u3400-\u9fff]+',ref+got):
            try:
                from pypinyin import Style,lazy_pinyin
            except ImportError:
                pass
            else:
                if lazy_pinyin(ref,style=Style.TONE3)==lazy_pinyin(got,style=Style.TONE3):
                    return np.asarray([at for _,at in tokens])
        raise ValueError('The recognized voice needs editorial review: '+result['text'])
    positions=sorted(matched)
    return np.interp(np.arange(len(ref)),positions,[matched[j] for j in positions])

def stamps(t):
    ms=round(t*1000)
    return f'{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}'

def loudness(ff,path):
    r=subprocess.run([str(ff),'-hide_banner','-i',str(path),'-af','loudnorm=I=-16:TP=-2:LRA=10:print_format=json','-f','null','-'],capture_output=True,check=True)
    return json.loads(re.search(rb'\{\s*"input_i".*?\}',r.stderr,re.S).group())

def gain(ff,path,desired):
    stats=loudness(ff,path)
    return min(desired-float(stats['input_i']),-2.0-float(stats['input_tp']))

def active_rms(signal):
    n=len(signal)//480
    if not n:
        return 0
    energy=np.mean(signal[:n*480].reshape(n,480)**2,axis=1)
    voiced=energy[energy>max(energy.max()*.012,.00002)]
    return float(np.sqrt(np.mean(voiced))) if len(voiced) else 0

def mix_voice_forward(ep,ff,voice,music,total):
    import sys
    root=Path(__file__).resolve().parents[4]
    authority=root/'WHFactory/project/work/wanwuhui_1125'
    sys.path.insert(0,str(authority))
    sys.path.insert(0,str(authority.parent/"migration_factory/runtime"))
    from promo.foreground import foreground_curve
    from promo_balance import master_stems, rms
    rules=json.loads((authority/"制作规则.json").read_text("utf-8-sig"))["music"]
    from brand_editor import MIX_PROFILE
    stage=ep/'audio-master';stage.mkdir(parents=True,exist_ok=True)
    n=round(total*48000)
    def pcm(path,channels,loop=False):
        cmd=[str(ff),'-nostdin','-v','error']+(['-stream_loop','-1'] if loop else [])+['-i',str(path),'-t',str(total),'-ar','48000','-ac',str(channels),'-f','f32le','-']
        x=np.frombuffer(subprocess.check_output(cmd),'<f4').astype(np.float64).reshape(-1,channels)
        return np.pad(x[:n],((0,max(0,n-len(x))),(0,0)))
    dry=pcm(voice,1)[:,0];bed=pcm(music,2,True)
    talking=foreground_curve(np.pad(dry,(0,(-len(dry))%480)))[:len(dry)]>.65
    if not talking.any() or rms(bed[talking])<1e-5: raise ValueError('缺少说话窗口或有效配乐')
    target=float(rules["speaking_margin_target_db"]);bed*=rms(dry[talking])/(rms(bed[talking])*10**(target/20))
    result=master_stems(stage,dry,bed,talking,rules)
    import shutil,hashlib
    shutil.copyfile(stage/'mix.wav',ep/'film/assets/mix.wav')
    result.update(source=str(Path(music).resolve()),source_sha256=hashlib.sha256(Path(music).read_bytes()).hexdigest())
    levels={name:float(loudness(ff,stage/(name+'-master.wav'))['input_i']) for name in ('voice','music')}
    return dict(mixProfile=MIX_PROFILE,mixLevels=levels,mixEvidence=result)

def make_audio(ep,groups,style,original_music=None):
    if not (ep/'plan.json').is_file(): raise ValueError('新制片项目缺少 plan.json 和原文 source')
    work=Path(__file__).resolve().parents[2]
    ff=work/'hyperframes-tools/ffmpeg/bin/ffmpeg.exe'
    assets=ep/'film/assets'
    assets.mkdir(parents=True,exist_ok=True)
    lines=(ep/'source-lines.txt').read_text('utf8').splitlines()
    if not lines:
        raise ValueError('缺少口播录音对应的文案')
    if len(lines)!=len(groups):
        raise ValueError('Scene count differs from narration')
    fps,sr=30,24000
    reference_level=0
    dry=ep/'dry'
    pacing=None
    plan={}
    if (ep/'plan.json').is_file():
        from voice_profile import voice_directory
        import speech_pauses
        dry=voice_directory(ep)
        if (ep/'plan.json').is_file():
            plan=json.loads((ep/'plan.json').read_text('utf-8-sig'))
            pacing=speech_pauses.rule_for(plan)
    manifest=dry/'voice-manifest.json'
    if (ep/'plan.json').is_file() and manifest.is_file():
        origin=json.loads(manifest.read_text('utf-8-sig')).get('reference')
        if origin and Path(origin).is_file():
            _,example=wavfile.read(origin)
            reference_level=active_rms(example.astype(np.float32)/32768)
    narration_tempo=1.
    if (ep/'plan.json').is_file():
        from voice_profile import playback_directory
        playback=playback_directory(ep)
        if playback!=dry:
            narration_tempo=json.loads((playback/'tempo-manifest.json').read_text('utf8'))['tempo']
            dry=playback
    segments=[]
    audio=[]
    pause_edits=[]
    frames=0
    for i,chunks in enumerate(groups):
        if characters(''.join(chunks))!=characters(lines[i]):
            raise ValueError('Caption script differs from narration line '+str(i+1))
        fn=dry/f'line_{i+1}.wav'
        rate,raw=wavfile.read(fn)
        out=json.loads(fn.with_suffix('.asr.json').read_text('utf8'))
        try:
            times=align(chunks,out)
        except ValueError as exc:
            raise ValueError(f'Scene {i+1}: {exc}') from exc
        x=raw.astype(np.float32)/32768
        if rate!=sr:
            factor=Fraction(sr,rate)
            x=resample_poly(x,factor.numerator,factor.denominator)
        x=sosfilt(butter(2,55,fs=sr,btype='highpass',output='sos'),x)
        if pacing:
            ends=[len(characters(lines[i][:m.start()])) for m in re.finditer(r'[。！？!?；;]',lines[i])]
            sentence_onsets=[times[k] for k in ends if 0<k<len(times)]
            boundaries=[len(characters(lines[i][:m.start()])) for m in re.finditer(r'[，、。！？；：,.!?;:]',lines[i])]
            phrase_onsets=[times[k] for k in boundaries if 0<k<len(times)]
            x,times,edits=speech_pauses.compact(x,sr,times,sentence_onsets,pacing,phrase_onsets)
            pause_edits.extend(dict(scene=i+1,**edit) for edit in edits)
        nz=np.flatnonzero(np.abs(x)>.003)
        left=max(0,nz[0]-round(sr*.06))
        right=min(len(x),nz[-1]+round(sr*.12))
        if i==0 and (ep/'plan.json').is_file():
            # The opening has a separate .20s pause. Count only the necessary
            # post-word tail when the complete line already fits three seconds.
            last=left+round(sr*(3-.06))
            if nz[-1]+round(sr*.035)<=last:
                right=min(right,last)
        x=x[left:right]
        if reference_level:
            current=active_rms(x)
            if current:
                x*=min(np.clip(reference_level/current,.65,1.58),.9/max(.001,np.max(np.abs(x))))
        edge=min(115,len(x)//2)
        x[:edge]*=np.linspace(0,1,edge)
        x[-edge:]*=np.linspace(1,0,edge)
        lead=.06 if i==0 else .19
        tail=.20 if i==0 else (.84 if i==len(groups)-1 else .30)
        if pacing:
            lead=.06 if i==0 else pacing['换镜入声前秒']
            tail=pacing['片尾垫秒'] if i==len(groups)-1 else pacing['换镜句尾垫秒']
        count=ceil((lead+len(x)/sr+tail)*fps)
        begin=frames/fps
        pad=np.zeros(round(count*sr/fps),np.float32)
        at=round(sr*lead)
        pad[at:at+len(x)]=x
        audio.append(pad)
        offsets=np.cumsum([0]+[len(characters(t)) for t in chunks[:-1]])
        ons=[begin+lead+max(0,float(times[int(k)])-left/sr-.06) for k in offsets]
        last_caption_end=min(begin+count/fps,begin+lead+len(x)/sr+.07)
        caps=[dict(start=a,end=b,text=t.replace('二零一六年','2016 年')) for a,b,t in zip(ons,ons[1:]+[last_caption_end],chunks)]
        segments.append(dict(start=begin,duration=count/fps,voiceEnd=begin+lead+len(x)/sr,spoken=lines[i],asr=out['text'],captions=caps))
        frames+=count
    total=frames/fps
    voice=ep/'narration.wav'
    music=ep/'music.wav'
    wavfile.write(voice,sr,np.round(np.concatenate(audio).clip(-.999,.999)*32767).astype(np.int16))
    if original_music is not None:
        music=Path(original_music).resolve()
        if not music.is_file(): raise FileNotFoundError(music)
    elif not music.exists():
        import sys
        kit=work.parent/'_kit'
        if str(kit) not in sys.path: sys.path.insert(0,str(kit))
        from science_score import compose
        plan=json.loads((ep/'plan.json').read_text('utf-8-sig'))
        compose(ep,plan,{'duration':total,'scenes':segments})
    elif abs(wavfile.read(music,mmap=True)[1].shape[0]/48000-total)>.001:
        raise ValueError('已有配乐与新时间轴长度不同；请明确选择重制，避免覆盖旧片配乐')
    levels=mix_voice_forward(ep,ff,voice,music,total)
    timing=dict(duration=total,scenes=segments,narrationTempo=narration_tempo,**levels)
    if pacing:
        timing['speechPauses']=dict(settings=pacing,edits=pause_edits)
    (ep/'timing.json').write_text(json.dumps(timing,ensure_ascii=False,indent=2),'utf8')
    return timing
