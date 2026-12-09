"""Join approved natural voice recordings using the onsite pause policy."""
from runtime_paths import path as runtime_path
import hashlib
import json
import math
import re
import struct
import subprocess
import sys
import wave
import tempfile
from voice_qc import check_audio, speech_difference, compare_speech
from render import load_voice_registry, valid_voice_cache
from store import FACTORY, DATA
from pathlib import Path
RATE = 24000
BRAND = '香港万物荟保健食品工厂'
TOOLS = Path(str(runtime_path('workspace') / 'WechatVideo/work/revision-tools'))
MODEL = TOOLS / 'sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17'
PYTHON = Path(str(runtime_path('workspace') / 'WechatVideo/_kit/runtime/python/python.exe'))
QUIET_BLOCK = RATE // 200  # 5 ms
QUIET_RMS_LIMIT = 300
QUIET_PEAK_LIMIT = 1000
VOICE_PEAK_MIN = 2000
MIN_QUIET_BLOCKS = 20
PRESERVE_EDGE_BLOCKS = 5
VOICE_CONTEXT_BLOCKS = 12
MIN_TOKEN_SPACING = .18
MAX_TOKEN_SPACING = 1.0
TOKEN_START_MARGIN = .03
TOKEN_END_MARGIN = .08
def yangping_calibration(identity):
    calibration = load_voice_registry().get('杨平', {}).get('calibration', {})
    expected = calibration.get('identity', {})
    if not expected or not isinstance(identity, dict):
        return None
    return calibration if all(identity.get(key) == value for key, value in expected.items()) else None


def is_new_yangping(identity):
    return yangping_calibration(identity) is not None


def approved_brand_sentence(voice, text, identity):
    calibration = yangping_calibration(identity) if voice == '杨平' else None
    # Historical calibration can still set timing thresholds, but an old
    # recording without the full versioned identity cannot be reused.
    pinned = calibration.get('identity', {}) if calibration else {}
    if not identity or not pinned.get('version') or pinned != identity:
        return None
    entry = calibration.get('approved_sentence', {}) if calibration else {}
    if not entry or text != entry.get('text'):
        return None
    path = (FACTORY / entry['file']).resolve()
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != entry.get('sha256'):
        raise ValueError('已通过厂名句缺失或指纹不符')
    return path

def brand_timing_defects(text, result, identity):
    """Fail closed on measured drag for the pinned model; do not splice voiced sound.

    SenseVoice has 60 ms timestamp steps. Both reviewed reference recordings
    measure 180 ms 物→荟, the rejected original 240 ms. This is a coarse
    screening threshold, not a phonetic measurement or a guarantee of delivery.
    """
    calibration = yangping_calibration(identity)
    if calibration is None or BRAND not in text or not isinstance(result, dict):
        return []
    tokens, times = result.get('tokens', []), result.get('timestamps', [])
    positions = [i for i in range(len(tokens)-len(BRAND)+1)
                 if all(tokens[i+j] in ({'荟','汇','会'} if ch == '荟' else {ch}) for j,ch in enumerate(BRAND))]
    if len(positions) != text.count(BRAND) or len(tokens) != len(times):
        return ['厂名识别定位失败']
    try:
        return ['厂名物—荟拖拍：识别间隔 %.2f 秒' % (times[i+4]-times[i+3])
                for i in positions if float(times[i+4])-float(times[i+3]) > calibration['brand_timing_max_seconds']]
    except (TypeError, ValueError, IndexError):
        return ['厂名识别时间戳异常']

def sense_timestamps(path):
    """Use the existing, isolated local recognizer; unavailable means no edit."""
    if not PYTHON.is_file() or not (MODEL / 'model.int8.onnx').is_file():
        return None
    try:
        proc = subprocess.run(
            [str(PYTHON), '-X', 'utf8', str(Path(__file__).resolve()), '--sense', str(path)],
            capture_output=True, timeout=30,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
        if proc.returncode:
            return None
        return json.loads(proc.stdout.decode('utf8').splitlines()[-1])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None

def merge_intervals(intervals):
    merged = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged

def quiet_zero(samples, position, lower, upper):
    """Pick a low-amplitude sample within 5 ms of a cut, inside the quiet run."""
    start = max(lower, position - QUIET_BLOCK)
    end = min(upper, position + QUIET_BLOCK + 1)
    return min(range(start, end), key=lambda index: abs(samples[index])) if start < end else position

def protect_brand(data, text, result, identity=None):
    """Conservatively shorten verified quiet interiors between brand characters."""
    if text.count(BRAND) != 1 or not isinstance(result, dict) or len(data) % 2:
        return data
    tokens = result.get('tokens', [])
    times = result.get('timestamps', [])
    if not isinstance(tokens, list) or not isinstance(times, list):
        return data
    if len(tokens) != len(times) or not tokens or any(not isinstance(t, str) for t in tokens):
        return data
    def matches(index):
        return all(tokens[index + offset] in ({'荟', '汇', '会'} if char == '荟' else {char})
                   for offset, char in enumerate(BRAND))
    positions = [i for i in range(len(tokens) - len(BRAND) + 1) if matches(i)]
    if len(positions) != 1:
        return data
    index = positions[0]
    try:
        timestamps = [float(t) for t in times[index:index + len(BRAND)]]
    except (ValueError, TypeError):
        return data
    duration = len(data) / (2 * RATE)
    if any(not math.isfinite(t) or not 0 <= t <= duration for t in timestamps):
        return data
    if any(b <= a for a, b in zip(timestamps, timestamps[1:])):
        return data
    samples = struct.unpack('<%dh' % (len(data) // 2), data)
    edits = []
    for pair_index, (a, b) in enumerate(zip(timestamps, timestamps[1:])):
        if b - a < MIN_TOKEN_SPACING or b - a > MAX_TOKEN_SPACING:
            continue
        # Timestamps mark token starts, not phoneme ends. Search only inside
        # the two-token interval; never infer a cut solely from token spacing.
        lo = max(0, math.ceil((a + TOKEN_START_MARGIN) * RATE / QUIET_BLOCK))
        hi = min(len(samples) // QUIET_BLOCK, math.floor((b + TOKEN_END_MARGIN) * RATE / QUIET_BLOCK))
        runs = []
        start = None
        for n in range(lo, hi):
            chunk = samples[n * QUIET_BLOCK:(n + 1) * QUIET_BLOCK]
            rms = math.sqrt(sum(x * x for x in chunk) / QUIET_BLOCK)
            quiet = rms < QUIET_RMS_LIMIT and max(map(abs, chunk)) < QUIET_PEAK_LIMIT
            if quiet and start is None:
                start = n
            if not quiet and start is not None:
                runs.append((start, n))
                start = None
        if start is not None:
            runs.append((start, hi))
        for start, end in runs:
            if end - start < MIN_QUIET_BLOCKS:
                continue
            left = samples[max(0, (start - VOICE_CONTEXT_BLOCKS) * QUIET_BLOCK):start * QUIET_BLOCK]
            right = samples[end * QUIET_BLOCK:min(len(samples), (end + VOICE_CONTEXT_BLOCKS) * QUIET_BLOCK)]
            if not left or not right or max(map(abs, left)) < VOICE_PEAK_MIN or max(map(abs, right)) < VOICE_PEAK_MIN:
                continue
            # Preserve 25 ms at either edge and cut only quiet interior.
            cut_start = quiet_zero(samples, (start + PRESERVE_EDGE_BLOCKS) * QUIET_BLOCK,
                                   start * QUIET_BLOCK, end * QUIET_BLOCK)
            cut_end = quiet_zero(samples, (end - PRESERVE_EDGE_BLOCKS) * QUIET_BLOCK,
                                 start * QUIET_BLOCK, end * QUIET_BLOCK)
            if cut_start < cut_end:
                edits.append((cut_start, cut_end))
    for start, end in reversed(merge_intervals(edits)):
        data = data[:start * 2] + data[end * 2:]
    return data

def _sense_cli(path):
    sys.path.insert(0, str(TOOLS / 'pylib'))
    import numpy as np
    import sherpa_onnx
    with wave.open(path, 'rb') as source:
        if (source.getnchannels(), source.getsampwidth(), source.getframerate()) != (1, 2, RATE):
            raise ValueError('invalid wav')
        audio = np.frombuffer(source.readframes(source.getnframes()), dtype='<i2').astype(np.float32) / 32768
    recognizer = sherpa_onnx.OfflineRecognizer.from_sense_voice(
        model=str(MODEL / 'model.int8.onnx'), tokens=str(MODEL / 'tokens.txt'),
        num_threads=2, language='zh', use_itn=False,
    )
    stream = recognizer.create_stream()
    stream.accept_waveform(RATE, audio)
    recognizer.decode_stream(stream)
    print(json.dumps({'tokens': list(stream.result.tokens), 'timestamps': list(stream.result.timestamps)}, ensure_ascii=False))

def pcm(path):
    with wave.open(str(path),'rb') as src:
        if (src.getnchannels(),src.getsampwidth(),src.getframerate())!=(1,2,RATE):raise ValueError('旁白必须为24k单声道PCM')
        return src.readframes(src.getnframes())

def quiet_edge(data,reverse=False):
    values=struct.unpack('<%dh'%(len(data)//2),data);block=RATE//100
    chunks=range(0,len(values),block)
    levels=[math.sqrt(sum(v*v for v in values[i:i+block])/max(1,len(values[i:i+block])))/32768 for i in chunks]
    if reverse:levels=list(reversed(levels))
    return next((i for i,v in enumerate(levels) if v>.005),len(levels))*.01

def join(groups, *, lead=.12,tail=.22,target=.38):
    if not groups or any(not group for group in groups):raise ValueError('旁白段落不能为空')
    if any(not 0<=v<=.5 for v in (lead,tail,target)):raise ValueError('自然停顿参数超出范围')
    chunks=[b'\0\0'*round(lead*RATE)];samples=round(lead*RATE);starts=[];gaps=[]
    for i,group in enumerate(groups):
        if i:
            existing=quiet_edge(groups[i-1][-1],True)+quiet_edge(group[0],False)
            extra=max(0.,target-existing);n=round(extra*RATE);chunks.append(b'\0\0'*n);samples+=n
            gaps.append({'existing_seconds':round(existing,3),'added_seconds':n/RATE,'target_seconds':target})
        for part in group:
            starts.append(samples);chunks.append(part);samples+=len(part)//2
    chunks.append(b'\0\0'*round(tail*RATE));samples+=round(tail*RATE)
    return b''.join(chunks),starts,gaps

def write(path,data):
    with wave.open(str(Path(path)),'wb') as out:
        out.setparams((1,2,RATE,0,'NONE','not compressed'));out.writeframes(data)

def split_spoken_clauses(text, punctuation='。！？!?'):
    """Split at punctuation outside parentheses, attaching immediately following pairs.

    Keep every original character, including spaces and punctuation, unchanged.
    """
    if not isinstance(text,str) or not isinstance(punctuation,str):
        raise TypeError('文本和标点须为字符串')
    if not text: return []
    pairs={'（':'）','(':')','【':'】','[':']'}
    quotes='”’」』》"\''
    parts=[]; start=0; i=0; stack=[]
    while i<len(text):
        char=text[i]
        if char in pairs:
            stack.append(pairs[char]);i+=1;continue
        if stack and char==stack[-1]:
            stack.pop();i+=1;continue
        if not stack and char in punctuation:
            j=i+1
            while j<len(text) and (text[j] in punctuation or text[j] in quotes): j+=1
            # An adjacent balanced parenthetical belongs to this preceding clause.
            while j<len(text) and text[j] in pairs:
                nested=[pairs[text[j]]];k=j+1
                while k<len(text) and nested:
                    c=text[k]
                    if c in pairs:nested.append(pairs[c])
                    elif c==nested[-1]:nested.pop()
                    k+=1
                if nested:break
                j=k
                while j<len(text) and (text[j] in punctuation or text[j] in quotes):j+=1
            parts.append(text[start:j]);start=j;i=j;continue
        i+=1
    if start<len(text):parts.append(text[start:])
    return parts


def sentence_texts(lines):
    """Use punctuation, not subtitle or shot boundaries, as speech boundaries."""
    return split_spoken_clauses(''.join(lines))


def reviewed_recording(registry, voice, text, identity=None):
    """Return an explicitly reviewed exact-sentence WAV, or None if absent.

    Entries are pinned by SHA-256; a missing or changed reviewed file is an
    error, never a silent fallback to a previously rejected cached recording.
    """
    registry = Path(registry)
    if not registry.is_file():
        return None
    entries = json.loads(registry.read_text(encoding='utf-8-sig'))
    def same_identity(entry):
        return identity is not None and entry.get('identity') == identity
    matches = [e for e in entries if e.get('voice') == voice and e.get('text') == text
               and same_identity(e)]
    if len(matches) > 1:
        raise ValueError('已审核配音存在重复记录')
    if not matches:
        return None
    entry = matches[0]
    path = Path(entry['file'])
    if not path.is_absolute():
        path = registry.parent / path
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != entry.get('sha256'):
        raise ValueError('已审核配音文件缺失或指纹不符')
    return path

def record_sentences(speech, voice, lines, folder, target=.38, reviewed_registry=None, fresh=False, seed=42, sentence_seeds=None):
    """Record complete sentences and add only missing sentence-boundary silence.

    Return the ordinary (text, WAV, start, end) cues used by the renderer.
    WAV durations include any inserted silence, so subtitles and shots share
    the exact same timeline as the concatenated narration.
    """
    sentences = sentence_texts(lines)
    if not sentences or ''.join(sentences) != ''.join(lines):
        raise ValueError('口播分句无法保留原文')
    recordings = []
    evidence = []
    identity = speech.voice_identity(voice) if hasattr(speech, 'voice_identity') else None
    for sentence_index, text in enumerate(sentences, 1):
        selected_seed = (sentence_seeds or {}).get(sentence_index - 1, seed)
        reviewed = reviewed_recording(reviewed_registry, voice, text, identity) if reviewed_registry and not fresh and selected_seed == 42 else None
        if reviewed is None and not fresh and selected_seed == 42:
            reviewed = approved_brand_sentence(voice, text, identity)
        failures = []
        attempts = []
        candidates = []
        for current_seed in dict.fromkeys((selected_seed, 43, 44, 45)):
            previous = None
            if reviewed is None and not fresh and current_seed != 42 and identity is not None:
                for source in (DATA / 'voice-cache').glob('*.source.json'):
                    try:
                        info = json.loads(source.read_text('utf-8-sig'))
                        if info.get('voice') != voice or info.get('text') != text or info.get('identity') != identity or info.get('seed', 42) != current_seed:
                            continue
                        candidate = source.with_suffix('').with_suffix('.wav')
                        if valid_voice_cache(candidate, voice, text, identity, current_seed):
                            previous = candidate
                            break
                    except (OSError, ValueError, TypeError):
                        continue
            path = reviewed if reviewed is not None else previous or speech.record(voice, text, seed=current_seed, fresh=fresh)
            if hasattr(speech, 'voice_identity') and speech.voice_identity(voice) != identity:
                raise ValueError('录制期间音色登记发生变化，需重新录制')
            path = Path(path)
            reviewed_source = reviewed is not None
            source_sha = hashlib.sha256(path.read_bytes()).hexdigest()
            actual_seed = None if reviewed_source else current_seed
            if reviewed_source:
                metadata_path = path.with_suffix('.source.json')
                if metadata_path.is_file():
                    try:
                        metadata = json.loads(metadata_path.read_text('utf-8-sig'))
                        if metadata.get('sha256') == source_sha and metadata.get('identity') == identity and metadata.get('text') == text:
                            actual_seed = metadata.get('seed')
                    except (OSError, ValueError, TypeError):
                        pass
            data = pcm(path)
            result = sense_timestamps(path)
            if not reviewed and BRAND in text and not is_new_yangping(identity):
                data = protect_brand(data, text, result, identity)
                # Verify the actual sound that will be used, including any edit.
                with tempfile.NamedTemporaryFile(suffix='.wav', delete=False) as tmp:
                    checked_path = Path(tmp.name)
                try:
                    write(checked_path, data)
                    result = sense_timestamps(checked_path)
                finally:
                    checked_path.unlink(missing_ok=True)
            comparison = compare_speech(data, text, result) if result else None
            confirmation = comparison.get('independent_asr') if comparison else None
            defects = check_audio(data, text, result, independent_asr=comparison)
            if not defects:
                defects.extend(brand_timing_defects(text, result, identity))
            attempt = {'source_path': str(path.resolve()), 'source_sha256': source_sha,
                       'reviewed': reviewed_source, 'seed': actual_seed, 'asr': result,
                       'independent_asr': confirmation, 'defects': list(defects)}
            attempts.append(attempt)
            actual = ''.join(result.get('tokens', [])) if isinstance(result, dict) else ''
            distance, length, ops = speech_difference(text, actual)
            substitutions = sum(max(i2-i1, j2-j1) for op,i1,i2,j1,j2 in ops if op == 'replace')
            samples = struct.unpack('<%dh' % (len(data)//2), data) if data and len(data)%2 == 0 else ()
            audible = bool(samples) and max(map(abs, samples)) >= 164
            catastrophic = not audible or not actual or max(distance, substitutions) >= max(1, (length + 1)//2)
            if not catastrophic:
                candidates.append((distance + len(defects), data, attempt))
            if not defects:
                recordings.append(data)
                evidence.append({'index': sentence_index, 'text': text, 'source_path': attempt['source_path'],
                                 'source_sha256': source_sha, 'reviewed': reviewed_source, 'seed': actual_seed,
                                 'asr': result, 'independent_asr': confirmation, 'attempts': attempts})
                break
            failures.append('种子%s：%s' % (current_seed, '；'.join(defects)))
            reviewed = None
        else:
            if not candidates:
                raise ValueError('配音待处理：第%d句无可用完整声音：%s' % (sentence_index, '；'.join(failures)))
            _, data, chosen = min(candidates, key=lambda x: x[0])
            recordings.append(data)
            evidence.append({'index': sentence_index, 'text': text, **chosen,
                             'attempts': attempts, 'suggested_listen': True,
                             'warning': '建议听第%d句' % sentence_index})
    if any(not data for data in recordings):
        raise ValueError('配音生成失败：空音频')
    cues = []
    cursor = 0
    for i, (text, data) in enumerate(zip(sentences, recordings)):
        if i + 1 < len(recordings):
            existing = quiet_edge(data, True) + quiet_edge(recordings[i + 1], False)
            data += b'\0\0' * max(0, round((target - existing) * RATE))
        path = Path(folder) / ('sentence-%04d.wav' % i)
        write(path, data)
        evidence[i]['final_pcm_sha256'] = hashlib.sha256(data).hexdigest()
        evidence[i]['final_samples'] = len(data) // 2
        start = cursor / RATE
        cursor += len(data) // 2
        cues.append((text, path, start, cursor / RATE))
    (Path(folder) / '配音逐句验收.json').write_text(json.dumps(
        {'voice': voice, 'voice_identity': identity, 'sample_rate': RATE, 'sample_format': 's16le-mono',
         'sentences': evidence}, ensure_ascii=False, indent=2), encoding='utf8')
    return cues

if __name__ == '__main__' and len(sys.argv) == 3 and sys.argv[1] == '--sense':
    _sense_cli(sys.argv[2])
