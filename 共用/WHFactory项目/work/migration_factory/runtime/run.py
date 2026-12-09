"""Dispatch a full factory edit with this package's versions and Windows paths."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from prepare import prepare

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[3]
PROJECT=ROOT/'project'
RUNTIME=ROOT/'runtime'
HWORK=RUNTIME/'history/h-work'
ENGINE=PROJECT/'work/wanwuhui_1125'
PYTHON=RUNTIME/'python/python.exe'
BASELINE=HERE/'golden-media.json'


def environment():
    env=dict(os.environ)
    env.update(WANWUHUI_BUNDLE=str(ROOT),VOICE_ASSETS=str(ROOT/'voice-assets'),
               APPDATA=str(ROOT/'voice-assets/roaming'),LOCALAPPDATA=str(ROOT/'voice-assets/local'),
               PYTHONHOME=str(RUNTIME/'python'),PYTHONUTF8='1',PYTHONIOENCODING='utf-8',
               PYTHONNOUSERSITE='1',PYTHONDONTWRITEBYTECODE='1',OPENBLAS_NUM_THREADS='1',
               PYTHONPATH=os.pathsep.join(map(str,[HWORK/'revision-tools/pylib',HERE])),
               PATH=os.pathsep.join(map(str,[RUNTIME/'pwsh',RUNTIME/'MixCut/bin',os.environ.get('PATH','')])))
    return env


def audited_versions(env):
    paths=['python/python.exe','MixCut/MixCut.exe','MixCut/bin/ffmpeg.exe','MixCut/bin/ffprobe.exe',
           'MixCut/bin/demucs.exe','MixCut/bin/whisper-cli.exe','pwsh/pwsh.exe',
           'fonts/msyh.ttc','fonts/msyhbd.ttc','mixcut-store/demucs-models/ggml-htdemucs-4s.bin',
           'mixcut-store/whisper-models/ggml-large-v3-turbo.bin','history/h-work/account-series/chronicle/check_speech.py']
    for relative in paths:
        if not (RUNTIME/relative).is_file():
            raise FileNotFoundError(RUNTIME/relative)
    commands=[
        [str(PYTHON),'-X','utf8','-c',
         "from importlib.metadata import version;import sys,json,sherpa_onnx,numpy,pypinyin,scipy,PIL;"
         "print(json.dumps({'Python':sys.version.split()[0],**{k:version(k) for k in ('numpy','scipy','sherpa-onnx','pillow','pypinyin')}}))"],
        [str(RUNTIME/'MixCut/bin/ffmpeg.exe'),'-version'],
        [str(RUNTIME/'MixCut/bin/ffprobe.exe'),'-version']
    ]
    for command in commands:
        out=subprocess.check_output(command,env=env,encoding='utf8')
        print(out.splitlines()[0])
    print('模型、字体和应用本体均已定位。')


def audit_golden(codes, env):
    records=json.loads(BASELINE.read_text('utf8'))
    for ep in codes or records:
        if ep not in records:
            raise ValueError('基准片号为 '+', '.join(records))
        row=records[ep]
        movie=PROJECT/row['file']
        with movie.open('rb') as f:
            actual=hashlib.file_digest(f,'sha256').hexdigest()
        if actual==row['sha256']:
            print(f'{ep} 原始 MP4 逐字节相同：{movie}')
            continue
        ff=RUNTIME/'MixCut/bin/ffmpeg.exe'
        streams=subprocess.check_output([ff,'-v','error','-i',movie,'-map','0:v:0','-map','0:a:0',
             '-c','copy','-f','streamhash','-hash','sha256','-'],env=env,encoding='utf8').splitlines()
        if streams!=row['encoded_streamhash']:
            raise ValueError(f'{ep} 成片音视频码流与源机不同，请对照项目中的 delivery.json、配音校验和手机校样：{movie}')
        print(f'{ep} 画面和音频码流逐字节相同，容器元数据有差异：{movie}')


def main(args):
    marker=PROJECT/'.portable-render.json'
    if not marker.is_file() or Path(json.loads(marker.read_text('utf8'))['root'])!=ROOT:
        prepare(ROOT)
    env=environment()
    if args[:1]==['--check']:
        audited_versions(env)
    elif args[:1]==['--verify']:
        audit_golden(args[1:],env)
    else:
        if args[:1]==['--python']:
            if len(args)<2:
                raise ValueError('--python 需要脚本名或 Python 参数')
            command=args[1:]
        else:
            command=[str(ENGINE/'produce_final.py'),*args]
        result = subprocess.call([str(PYTHON),'-B','-u','-X','utf8',*command],cwd=PROJECT,env=env)
        if result == 0 and args[:1] != ['--python'] and '--brand-preview' not in args and '--historical-archive' not in args:
            rules = json.loads((ENGINE/'制作规则.json').read_text('utf-8-sig'))
            bridge = ROOT / rules.get('matrix_delivery_script', '')
            if bridge.is_file():
                codes = [word for word in args if word.isdecimal()] or rules['current_episodes']
                result = subprocess.call([str(PYTHON), '-B', '-X', 'utf8', str(bridge), 'factory',
                                          '--project', str(PROJECT), *codes], env=env)
        return result
    return 0


if __name__=='__main__':
    raise SystemExit(main(sys.argv[1:]))
