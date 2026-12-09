"""Reusable local SenseVoice checks for narration and rendered audio."""
from runtime_paths import path as runtime_path
import hashlib
import difflib
import json
import math
import os
import subprocess
import tempfile
import wave
import re
import struct
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(str(runtime_path('workspace') / '万物荟/WWHP/tools/pylib'))))
from pypinyin import lazy_pinyin, Style

RATE = 24000

def characters(text):
    return "".join(c for c in text if not unicodedata.category(c).startswith(("P", "Z")) and not c.isspace())

def syllables(text):
    return lazy_pinyin(text, style=Style.TONE3, neutral_tone_with_five=True, errors=lambda x: list(x))

def ambiguous_de(text, result):
    """Only a contextual neutral grammatical particle is eligible for review."""
    if not isinstance(result,dict) or not isinstance(result.get('tokens'),list): return False
    expected=characters(text); actual=characters(''.join(result['tokens']))
    if len(expected)!=len(actual): return False
    diffs=[i for i,(a,b) in enumerate(zip(expected,actual)) if a!=b]
    if not diffs: return False
    complements=('好','多','少','快','慢','稳','准','清','明','到','长','短','够')
    return all({expected[i],actual[i]}=={'得','的'} and i>0 and i+1<len(expected)
               and expected[i+1] in complements for i in diffs)


def independent_whisper(data):
    """Run local Whisper against the actual PCM; failure is evidence, not approval."""
    from store import FACTORY
    info={'model':'whisper.cpp ggml-large-v3-turbo','pcm_sha256':hashlib.sha256(data).hexdigest(), 'text':None}
    ff=FACTORY/'tools/MixCut/bin/ffmpeg.exe';exe=FACTORY/'tools/MixCut/bin/whisper-cli.exe'
    model=FACTORY/'tools/whisper-models/ggml-large-v3-turbo.bin';run=FACTORY/'run'
    if not ff.is_file() or not exe.is_file() or not model.is_file():
        info['error']='独立识别模型不可用';return info
    run.mkdir(parents=True,exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(prefix='second-asr-',dir=run) as d:
            folder=Path(d);relative=folder.relative_to(FACTORY)
            with wave.open(str(folder/'source.wav'),'wb') as out:
                out.setparams((1,2,RATE,0,'NONE','not compressed'));out.writeframes(data)
            flags=getattr(subprocess,'CREATE_NO_WINDOW',0)
            subprocess.run([str(ff),'-nostdin','-v','error','-i',str(folder/'source.wav'),'-ar','16000','-ac','1','-c:a','pcm_s16le',str(folder/'audio.wav')],check=True,capture_output=True,timeout=120,creationflags=flags)
            subprocess.run([str(exe),'-m','tools/whisper-models/ggml-large-v3-turbo.bin','-f',str(relative/'audio.wav'),'-l','zh','-t','4','-otxt','-of',str(relative/'result')],cwd=FACTORY,check=True,capture_output=True,timeout=600,creationflags=flags)
            info['text']=(folder/'result.txt').read_text('utf-8-sig').strip()
    except (OSError,ValueError,subprocess.SubprocessError) as exc:
        info['error']=str(exc) or type(exc).__name__
    return info


def independently_confirmed(data, text, result, confirmation):
    return (ambiguous_de(text,result) and isinstance(confirmation,dict)
            and confirmation.get('model')=='whisper.cpp ggml-large-v3-turbo'
            and confirmation.get('pcm_sha256')==hashlib.sha256(data).hexdigest()
            and isinstance(confirmation.get('text'),str)
            and characters(confirmation['text'])==characters(text))

def speech_difference(text, actual):
    """Treat single-model substitutions as uncertain, not proven errors."""
    expected, actual = characters(text), characters(actual)
    ops = difflib.SequenceMatcher(a=expected, b=actual, autojunk=False).get_opcodes()
    structural = sum(max(i2-i1, j2-j1) for op,i1,i2,j1,j2 in ops
                     if op in ('insert','delete') or (op == 'replace' and i2-i1 != j2-j1))
    return structural, len(expected), ops


def compare_speech(data, text, result):
    """Compare both recognizers only for substitutions that are not near sounds."""
    expected = characters(text)
    actual = characters(''.join(result.get('tokens', []))) if isinstance(result, dict) else ''
    distance, length, ops = speech_difference(expected, actual)
    substitutions = [(i, j) for op,i1,i2,j1,j2 in ops if op == 'replace' and i2-i1 == j2-j1
                     for i,j in zip(range(i1,i2),range(j1,j2))]
    def near(a, b):
        if {a,b} in ({'跟','给'}, {'得','的'}): return True
        pa, pb = (re.sub(r'\d', '', x) for x in (syllables(a)[0], syllables(b)[0]))
        if pa == pb: return True
        strip = lambda p: re.sub(r'^(zh|ch|sh|[bpmfdtnlgkhjqxrzcsyw])', '', p)
        return bool(strip(pa)) and strip(pa) == strip(pb)
    suspect = [(i,j) for i,j in substitutions if not near(expected[i],actual[j])]
    confirmation = independent_whisper(data) if suspect else None
    second = characters(confirmation.get('text') or '') if confirmation else ''
    corroborated = []
    if second and len(second) == len(expected):
        corroborated = [i for i,j in suspect if second[i] == actual[j] and second[i] != expected[i]]
    return {'expected': expected, 'recognized': actual, 'structural_errors': distance,
            'substitutions': len(substitutions), 'corroborated': corroborated,
            'independent_asr': confirmation, 'expected_length': length}


def check_audio(data, text, result, *, pause_limit=.45, independent_asr=None):
    """Return explicit defects; recognizer failure never passes. PCM is mono 24 kHz."""
    if not data or len(data) % 2:
        return ["音频为空或损坏"]
    if max(map(abs, struct.unpack('<%dh' % (len(data)//2), data)), default=0) < 164:
        return ["整句没有声音"]
    if not isinstance(result, dict) or not isinstance(result.get("tokens"), list) or not isinstance(result.get("timestamps"), list):
        return ["SenseVoice 识别失败"]
    tokens, times = result["tokens"], result["timestamps"]
    if len(tokens) != len(times) or not tokens:
        return ["SenseVoice 时间戳缺失"]
    actual = characters("".join(tokens))
    expected = characters(text)
    errors = []
    comparison = independent_asr if isinstance(independent_asr,dict) and 'structural_errors' in independent_asr else compare_speech(data,text,result)
    if comparison['structural_errors'] or comparison['corroborated']:
        errors.append(f"识别文字不符：期望「{expected}」，识别「{actual}」")
        return errors
    if len(tokens) != len(expected) or any(len(t) != 1 for t in tokens):
        return ["SenseVoice 无法逐字定位停顿"]
    try:
        times = [float(t) for t in times]
        if any(not math.isfinite(t) or t < 0 or t > len(data)/2/RATE for t in times) or any(b <= a for a, b in zip(times, times[1:])):
            return ["SenseVoice 时间戳异常"]
    except (TypeError, ValueError):
        return ["SenseVoice 时间戳异常"]
    allowed = set()
    count = 0
    for c in text:
        if unicodedata.category(c).startswith("P"):
            allowed.add(count)
        elif not c.isspace():
            count += 1
    samples = struct.unpack("<%dh" % (len(data)//2), data)
    block = RATE//100
    silent = []
    for pos in range(0, len(samples)-block+1, block):
        frame = samples[pos:pos+block]
        silent.append(math.sqrt(sum(x*x for x in frame)/block) < 164)
    start = None
    runs = []
    for i, quiet in enumerate(silent + [False]):
        if quiet and start is None: start = i
        elif not quiet and start is not None:
            if (i-start)*.01 > pause_limit: runs.append((start*.01, i*.01))
            start = None
    for a,b in runs:
        if a <= times[0] or b >= times[-1]: continue
        boundary = next((i for i in range(1,len(times)) if times[i-1] <= a and b <= times[i]), None)
        if boundary is None or boundary not in allowed:
            errors.append(f"非标点处停顿 {b-a:.2f} 秒（{a:.2f}–{b:.2f} 秒）")
    # An abrupt cut at the physical file edge is definite evidence of truncation.
    edge = samples[-min(len(samples), RATE//100):]
    if edge and math.sqrt(sum(x*x for x in edge)/len(edge)) > 164:
        errors.append("句尾音频在有声状态结束，疑似截尾")
    return errors
