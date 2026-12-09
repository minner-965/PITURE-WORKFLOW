"""Record the three approved scripts using the local VoiceStudio Q8 character."""
from factory_locations import BUNDLE
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
from scipy.io import wavfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from record import take
from sound import asr_many, clean, locate

BOOK = {code: script for path in sorted(HERE.glob('*口播.json'))
        for code, script in json.loads(path.read_text('utf8')).items()}
RULES = json.loads((HERE.parent / '制作规则.json').read_text('utf8'))
sys.path.insert(0, str(Path('F:/codex/矩阵制片/content')))
from contextlib import ExitStack
from render import Speech
from store import configured_voices
VOICE = os.environ.get('MIXCUT_FACTORY_VOICE') or configured_voices()[0]
if VOICE not in configured_voices():
    raise ValueError('音色未在 MixCut 设置中启用')
with ExitStack() as _stack:
    IDENTITY = Speech(_stack).voice_identity(VOICE)
VOICE_DIR = 'voice-' + hashlib.sha256(json.dumps(IDENTITY, sort_keys=True, ensure_ascii=False).encode('utf8')).hexdigest()[:16]
PROFILE = {'id': IDENTITY['voice_sha256'], 'reference_sha256': IDENTITY['voice_sha256']}
ENGINE = IDENTITY['engine']
URL = 'http://127.0.0.1:43917'
SPEAKER = dict(id=PROFILE['id'], name=VOICE, engine=ENGINE)


def save(path, value):
    temp = path.with_suffix('.part.json')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), 'utf8')
    os.replace(temp, path)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def qc(lines, file):
    asr_many([file])
    info = json.loads(file.with_suffix('.asr.json').read_text('utf8'))
    info['tokens'] = [str(t).replace('3', '三').replace('2', '两').replace('1', '一') for t in info['tokens']]
    score, _, _, diffs, heard = locate(lines, info)
    print(file.name, round(score, 3), diffs, heard, flush=True)
    return dict(score=round(score, 5), differences=diffs, heard=heard)


def render(code, index, seed, prompt=None, pronunciation_aliases=None):
    folder = HERE / code / VOICE_DIR / 'takes'
    lines = BOOK[code]['blocks'][index]
    text = ''.join(lines)
    stem = f'part{index+1}-{seed}'
    take(code, index, text, name=stem, seed=seed, folder=folder, speaker=SPEAKER,
         spoken_text=prompt, studio_url=URL, pronunciation_aliases=pronunciation_aliases)
    file = folder / (stem + '.wav')
    return file, qc(lines, file)


def joined_take(code, index, choice, record_missing=False):
    folder = HERE / code / VOICE_DIR / 'takes'
    segments, inputs = [], []
    for part in choice['splice']:
        file = folder / f"part{index + 1}-{part['seed']}.wav"
        if record_missing:
            render(code, index, part['seed'], part.get('prompt'), part.get('pronunciation_aliases'))
        if not file.exists():
            return None
        original = json.loads(file.with_suffix('.source.json').read_text('utf8'))
        if original.get('identity') != IDENTITY or original.get('sha256') != digest(file):
            raise ValueError(f'补录不属于当前音色 {file}')
        if (original['text'], original['profile'], original['engine']) != (
                ''.join(BOOK[code]['blocks'][index]), SPEAKER['id'], ENGINE):
            raise ValueError(f'补录来源不匹配 {file}')
        sr, x = wavfile.read(file)
        if sr != 24000 or x.ndim != 1 or x.dtype != np.int16:
            raise ValueError(f'补录采样格式发生变化 {file}')
        start = round(part.get('from', 0) * sr)
        stop = round(part['to'] * sr) if 'to' in part else len(x)
        segments.append(x[start:stop].astype(float))
        inputs.append(dict(file=file.name, sha256=digest(file), samples=[start,stop]))
    file = folder / choice['file']
    manifest = file.with_suffix('.source.json')
    if file.exists() and manifest.exists() and json.loads(manifest.read_text('utf8')).get('parts') == inputs:
        return file
    a, b = segments
    n = round(sr * .018)
    fade = np.linspace(0, 1, n)
    joined = np.concatenate([a[:-n], (1-fade)*a[-n:] + fade*b[:n], b[n:]])
    temp = file.with_suffix('.part.wav')
    wavfile.write(temp, sr, np.rint(joined).astype(np.int16))
    os.replace(temp, file)
    save(manifest, dict(text=original['text'], profile=SPEAKER['id'], studio='cosyvoice-cli',
                        engine=ENGINE, identity=IDENTITY, sha256=digest(file), parts=inputs, crossfade_samples=n))
    return file


def trim_silence(y, sr):
    size = sr//100
    level = np.sqrt(np.mean((y[:len(y)//size*size].reshape(-1,size)/32768.0)**2, axis=1))
    active = np.flatnonzero(level > max(.002, np.percentile(level, 85)*.035))
    first, last = max(0,(active[0]-7)*size), min(len(y),(active[-1]+14)*size)
    return y[first:last].copy(), int(first), int(last)


def assemble(code, overrides):
    blocks = BOOK[code]['blocks']
    folder = HERE / code / VOICE_DIR
    parts, sources, cursor = [], [], 0
    for i, lines in enumerate(blocks):
        choice = overrides.get(i, {})
        seed = choice.get('seed', 42)
        file = (joined_take(code, i, choice) if 'splice' in choice else
                folder / 'takes' / f'part{i+1}-{seed}.wav')
        if file is None or not file.exists():
            return
        provenance = json.loads(file.with_suffix('.source.json').read_text('utf8'))
        if provenance.get('identity') != IDENTITY or provenance.get('sha256') != digest(file):
            raise ValueError(f'配音不属于当前登记音色 {file}')
        sr, wav = wavfile.read(file)
        if sr != 24000 or wav.dtype != np.int16 or wav.ndim != 1:
            raise ValueError(f'Unexpected audio format {file} {sr} {wav.dtype} {wav.shape}')
        audio, start, end = trim_silence(wav, sr)
        fade = round(.007*sr)
        audio[:fade] = audio[:fade]*np.linspace(0,1,fade)
        audio[-fade:] = audio[-fade:]*np.linspace(1,0,fade)
        if parts:
            gap = np.zeros(round(.20*sr), dtype=np.int16)
            parts.append(gap)
            cursor += len(gap)
        sources.append(dict(file=str(file.relative_to(folder)), sha256=digest(file), seed=seed,
                            first_sample=cursor, last_sample=cursor+len(audio), trim=[start,end],
                            script=''.join(lines), readback=qc(lines, file)))
        parts.append(audio)
        cursor += len(audio)
    out = folder/'raw.wav'
    temp = folder/'raw.part.wav'
    wavfile.write(temp, sr, np.concatenate(parts))
    os.replace(temp,out)
    check = qc([line for block in blocks for line in block], out)
    save(folder/'raw.source.json', dict(studio='cosyvoice-cli', identity=IDENTITY, profile=SPEAKER['id'],name=VOICE,
         engine=ENGINE, model='CosyVoice3-2512_Q8_0', reference_sha256=PROFILE['reference_sha256'],
         original_speed=1, sample_rate=sr, sha256=digest(out), seconds=round(cursor/sr,4),
         script=''.join(''.join(b) for b in blocks), parts=sources, readback=check))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('codes',nargs='*',default=list(BOOK))
    parser.add_argument('--take',type=int,help='1-based block number')
    parser.add_argument('--seed',type=int,default=42)
    parser.add_argument('--prompt')
    parser.add_argument('--assemble', action='store_true')
    args = parser.parse_args()
    for code in args.codes:
        choices = HERE / code / VOICE_DIR / 'approved-takes.json'
        overrides = {int(k)-1: (v if isinstance(v,dict) else {'seed':v})
                     for k,v in json.loads(choices.read_text('utf8')).items()} if choices.is_file() else {}
        if not args.assemble:
            for index in (range(len(BOOK[code]['blocks'])) if args.take is None else [args.take-1]):
                selection = overrides.get(index,{}) if args.take is None else {}
                if 'splice' in selection:
                    joined_take(code, index, selection, record_missing=True)
                else:
                    render(code,index,selection.get('seed',args.seed),selection.get('prompt',args.prompt),
                           selection.get('pronunciation_aliases'))
        assemble(code, overrides)


if __name__ == '__main__':
    main()
