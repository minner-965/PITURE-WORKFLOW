"""Validated 48 kHz mono audio assembly for the onsite dynamic timeline."""
import json
import subprocess
import wave
from pathlib import Path

RATE = 48000
FPS = 25


def build_track(shots, output, ffmpeg, ffprobe, workdir):
    """Render sequential shot audio into a single PCM WAV.

    shots: [{first,last,audio:{mode:'silent'|'original'|'existing',file?,
             start?,end?}}]. Times are seconds and frame numbers are 25 fps.
    Original intervals may be slowed to fit 0.69–1.0, never looped.
    Existing audio must fit in its segment; missing sound fails closed.
    This function does not add BGM; the onsite mixer handles that separately.
    """
    workdir=Path(workdir); workdir.mkdir(parents=True,exist_ok=True)
    chunks=[]; cursor=0
    def call(args):
        result=subprocess.run([str(x) for x in args],capture_output=True)
        if result.returncode: raise ValueError('音轨处理失败：'+result.stderr.decode('utf8','replace')[-600:])
        return result.stdout
    for i,shot in enumerate(shots):
        first,last=shot['first'],shot['last']
        if type(first) is not int or type(last) is not int or first!=cursor or last<=first:
            raise ValueError('音频镜头帧必须连续')
        cursor=last; samples=(last-first)*(RATE//FPS); duration=(last-first)/FPS
        audio=shot.get('audio')
        if not isinstance(audio,dict) or audio.get('mode') not in ('silent','original','existing'):
            raise ValueError('每镜须明确指定音频模式')
        mode=audio['mode']; chunk=workdir/f'audio-{i:04}.wav'
        if mode=='silent':
            if set(audio)!={'mode'}: raise ValueError('静音镜头不能指定音源')
            with wave.open(str(chunk),'wb') as out:
                out.setnchannels(1);out.setsampwidth(2);out.setframerate(RATE);out.writeframes(b'\0\0'*samples)
        else:
            source=Path(audio.get('file') or '')
            if not source.is_file(): raise ValueError('音频源不存在：'+str(source))
            info=json.loads(call([ffprobe,'-v','error','-show_streams','-show_format','-of','json',source]))
            streams=[s for s in info['streams'] if s.get('codec_type')=='audio']
            if not streams: raise ValueError('音频源没有音轨：'+str(source))
            available=float(streams[0].get('duration') or info['format'].get('duration') or 0)
            start=float(audio.get('start',0)); end=float(audio.get('end',available))
            if start<0 or end<=start or end>available+1/RATE: raise ValueError('音频源区间无效')
            length=end-start
            if mode=='existing':
                if length>duration+1/RATE: raise ValueError('现成配音超出镜头，不允许截尾')
                tempo=1.0
            else:
                tempo=length/duration
                if not .69<=tempo<=1.0001: raise ValueError('原声速度须与现场画面一致，限制在0.69–1.0')
            filt=f'atrim=start={start:.9f}:end={end:.9f},asetpts=PTS-STARTPTS,atempo={tempo:.10f},aresample={RATE},apad,atrim=end_sample={samples}'
            call([ffmpeg,'-nostdin','-v','error','-y','-i',source,'-map','0:a:0','-af',filt,'-ar',RATE,'-ac','1','-c:a','pcm_s16le',chunk])
        with wave.open(str(chunk),'rb') as w:
            if (w.getframerate(),w.getnchannels(),w.getsampwidth(),w.getnframes())!=(RATE,1,2,samples):
                raise ValueError('生成音频格式或帧数不符')
        chunks.append(chunk)
    if not chunks: raise ValueError('没有音频镜头')
    with wave.open(str(output),'wb') as out:
        out.setnchannels(1);out.setsampwidth(2);out.setframerate(RATE)
        for p in chunks:
            with wave.open(str(p),'rb') as src: out.writeframes(src.readframes(src.getnframes()))
    return {'file':str(output),'samples':cursor*(RATE//FPS),'sample_rate':RATE,'channels':1}
