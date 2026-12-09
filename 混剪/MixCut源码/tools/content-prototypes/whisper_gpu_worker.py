"""Optional isolated Whisper transcription; never writes the production database."""
import argparse
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
BIN = ROOT / 'publish' / 'bin'
RUNTIME = Path(os.environ.get('LOCALAPPDATA', '')) / 'MixCut/runtime/whisper-v1.9.0-cuda118'
GPU = RUNTIME / 'runtime/Release/whisper-cli.exe'
DLL = RUNTIME / 'nvidia-cublas-11.11.3.6'
MODEL = BIN / 'ggml-large-v3-turbo.bin'
CPU = BIN / 'whisper-cli.exe'
FFMPEG = BIN / 'ffmpeg.exe'
sys.path.insert(0, 'F:/codex/矩阵制片/content')
from benchmarks import suspect_transcript


def run(input_path, output_path, gpu=GPU, cpu=CPU, model=MODEL, ffmpeg=FFMPEG, dll=DLL):
    input_path, output_path = Path(input_path).resolve(), Path(output_path).resolve()
    if not input_path.is_file():
        raise ValueError('输入文件不存在')
    if output_path.exists():
        raise ValueError('输出文件已存在，拒绝覆盖')
    output_path.parent.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    failures = []
    with tempfile.TemporaryDirectory(prefix='mixcut_asr_') as temp:
        temp = Path(temp)
        wav = temp / 'audio.wav'
        flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
        decode = subprocess.run([str(ffmpeg), '-v', 'error', '-y', '-i', str(input_path), '-vn', '-ac', '1', '-ar', '16000', '-c:a', 'pcm_s16le', str(wav)], capture_output=True, timeout=600, creationflags=flags)
        if decode.returncode or not wav.exists():
            raise ValueError('音频提取失败：' + decode.stderr.decode('utf-8', 'replace')[-500:])
        result = None
        for backend, executable in [('cuda', gpu), ('cpu', cpu)]:
            prefix = temp / backend
            env = os.environ.copy()
            env['PATH'] = os.pathsep.join([str(dll), str(Path(gpu).parent), env.get('PATH', '')])
            command = [str(executable), '-m', str(model), '-f', str(wav), '-l', 'zh', '-t', '2', '-oj', '-of', str(prefix)]
            if backend == 'cpu':
                command.append('-ng')
            try:
                process = subprocess.run(command, capture_output=True, timeout=3600, env=env, creationflags=flags)
                log = (process.stdout + process.stderr).decode('utf-8', 'replace')
                if process.returncode:
                    raise ValueError('退出码 %s: %s' % (process.returncode, log[-500:]))
                if backend == 'cuda' and 'using CUDA0 backend' not in log:
                    raise ValueError('未确认使用 CUDA0 后端')
                data = json.loads(prefix.with_suffix('.json').read_text(encoding='utf-8'))
                if not isinstance(data.get('transcription'), list):
                    raise ValueError('结果缺少 transcription 列表')
                cues = []
                for item in data['transcription']:
                    a, b = item['offsets']['from'] / 1000, item['offsets']['to'] / 1000
                    text = str(item['text']).strip()
                    if a < 0 or b <= a:
                        raise ValueError('字幕时间无效')
                    if text:
                        cues.append({'start': a, 'end': b, 'text': text})
                compact = ''.join(re.sub(r'[\s，。！？、,.!?]+', '', c['text']) for c in cues)
                boilerplate = ('字幕志愿者', '字幕由', '请不吝点赞订阅转发打赏支持', '明镜与点点栏目', '优优独播剧场', 'MINGPAO')
                mixed_warning = '含疑似片尾署名或识别幻觉，请逐句核实' if any(s.lower() in compact.lower() for s in boilerplate) else ''
                result = {'source': str(input_path), 'backend': backend, 'cues': cues,
                          'warning': suspect_transcript(cues) or mixed_warning or ('无识别文本，需核实音轨' if not cues else ''),
                          'failures': failures, 'elapsed_seconds': round(time.monotonic() - started, 3)}
                break
            except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as exc:
                failures.append({'backend': backend, 'error': str(exc)[:800]})
        if result is None:
            raise RuntimeError(json.dumps(failures, ensure_ascii=False))
        # Exclusive create: a concurrent worker cannot overwrite an existing result.
        with output_path.open('x', encoding='utf-8') as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input')
    parser.add_argument('output')
    parser.add_argument('--gpu-cli', default=GPU)
    args = parser.parse_args()
    try:
        result = run(args.input, args.output, gpu=Path(args.gpu_cli))
        print(json.dumps({'output': str(Path(args.output).resolve()), 'backend': result['backend'], 'cues': len(result['cues']), 'warning': result['warning'], 'failures': result['failures']}, ensure_ascii=False))
    except Exception as exc:
        print(json.dumps({'error': str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
