"""Build a pitch-preserved, word-aligned timeline from the approved VoiceStudio takes."""
from caption_bridge import display_caption, display_captions
import hashlib
import json
import os
import subprocess
import sys

import numpy as np

from brief import ROOT, zhenzhen_batch
from cut import FPS
from episode_voice import edit_breaths, punctuation, quiet_spans
from fresh_library import write_json
from media_index import FF
from single_line import load
from sound import RATE, asr_many, clean, leveled, locate, pcm, read
from voice_tempo import inspect_pauses, pitch_hz


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def align(lines, audio_file):
    data = load(audio_file.with_suffix('.asr.json'))
    numerals = str.maketrans({'1': '一', '2': '两', '3': '三'})
    data['tokens'] = [str(token).translate(numerals) for token in data['tokens']]
    return locate(lines, data)


def trim_paced_gaps(audio, onsets, breaks, policy):
    """Catch pauses with room tone after time stretching, keeping each word's edges."""
    spans, levels = quiet_spans(audio, onsets)
    cuts = []
    for a, b in spans:
        if a == 0 or b == levels:
            continue
        duration = (b-a)/100
        position = int(np.searchsorted(onsets, (a+b)/200))
        kind = breaks.get(position, 'within_phrase')
        if duration <= policy['limits'][kind]+.035:
            continue
        keep = policy['targets'][kind]
        lo = round((a/100+keep/2)*RATE)
        hi = round((b/100-keep/2)*RATE)
        cuts.append((lo, hi))
    if not cuts:
        return audio, lambda seconds: seconds, []
    joined = []
    cursor = 0
    edge = round(.006*RATE)
    audio = audio.copy()
    for lo, hi in cuts:
        audio[lo-edge:lo] *= np.linspace(1,0,edge)
        audio[hi:hi+edge] *= np.linspace(0,1,edge)
        joined.append(audio[cursor:lo])
        cursor = hi
    joined.append(audio[cursor:])
    intervals = [(lo/RATE, hi/RATE) for lo,hi in cuts]
    def mapped(seconds):
        return seconds - sum(np.clip(seconds-lo,0,hi-lo) for lo,hi in intervals)
    return np.concatenate(joined), mapped, intervals


def timeline(code, rules, record_missing=True):
    batch = zhenzhen_batch(code, rules)
    episode = load(ROOT / batch['scripts'])[code]
    stage = ROOT / 'new' / code
    blocks = episode['blocks']
    text = ''.join(''.join(block) for block in blocks)
    recorder = [sys.executable, '-X', 'utf8', str(ROOT / 'new/record_zhenzhen.py'), code]
    from contextlib import ExitStack
    sys.path.insert(0, 'F:/codex/矩阵制片/content')
    from render import Speech
    with ExitStack() as stack:
        identity = Speech(stack).voice_identity(batch['voice'])
    studio = stage / ('voice-' + hashlib.sha256(json.dumps(identity, sort_keys=True, ensure_ascii=False).encode('utf8')).hexdigest()[:16])
    raw = studio / 'raw.wav'
    source_file = studio / 'raw.source.json'
    recorder_env = dict(os.environ, MIXCUT_FACTORY_VOICE=batch['voice'])
    stale = (not raw.exists() or not source_file.exists() or load(source_file).get('script') != text
             or load(source_file).get('identity') != identity or load(source_file).get('sha256') != digest(raw))
    if record_missing and stale:
        subprocess.run(recorder, check=True, env=recorder_env)
    source = load(source_file)
    approvals = studio / 'approved-takes.json'
    if approvals.exists():
        chosen = {}
        for block_number, choice in load(approvals).items():
            if not isinstance(choice, dict):
                choice = {'seed': choice}
            seed = choice['seed']
            chosen[int(block_number)-1] = (seed, choice.get('file', f'part{block_number}-{seed}.wav'))

        def missing_choices(manifest):
            return [i+1 for i, part in enumerate(manifest['parts']) if i in chosen
                    and (part['seed'], (studio/part['file']).name) != chosen[i]]

        if missing_choices(source):
            subprocess.run(recorder + ['--assemble'], check=True, env=recorder_env)
            source = load(source_file)
            if record_missing and missing_choices(source):
                subprocess.run(recorder, check=True, env=recorder_env)
                source = load(source_file)
            if missing := missing_choices(source):
                raise ValueError(f'{code} 下列段落缺少已选定的录音 {missing}')
    profile = rules['voice']['additional_profiles'][batch['voice']]
    if (source.get('identity') != identity or source.get('profile') != identity['voice_sha256']
            or source.get('engine') != identity['engine'] or source.get('script') != text
            or digest(raw) != source.get('sha256')):
        raise ValueError(f'{code} 的配音来源、参考录音或文稿不匹配')
    pace = batch['pacing']
    voice = dict(rules['voice'], tempo=1.0, pause_review=pace['pause_review'])  # already applied in Speech.record
    rate = voice['tempo']
    mono = read(raw)
    mono, _, _ = leveled(mono)
    mono *= min(1., .93 / max(np.max(np.abs(mono)), 1e-9))
    lead = pace['lead_seconds']
    mono = np.pad(mono, (round(lead*RATE), round(pace['tail_seconds']*RATE)))

    onsets, source_checks, block_starts = [], [], []
    sr = source['sample_rate']
    for lines, part in zip(blocks, source['parts'], strict=True):
        take = studio / part['file']
        if digest(take) != part['sha256'] or part['script'] != ''.join(lines):
            raise ValueError(f'分段配音已变更 {take}')
        score, times, _, differences, heard = align(lines, take)
        if score < .90:
            raise ValueError(f'{take.name} 请核对 {differences}')
        block_starts.append(lead + part['first_sample']/sr)
        shift = lead + (part['first_sample'] - part['trim'][0])/sr
        onsets.extend((shift + times).clip(block_starts[-1], lead + part['last_sample']/sr))
        source_checks.append(dict(file=part['file'], heard=heard, differences=differences, score=round(score,4)))
    onsets = np.maximum.accumulate(onsets)
    breaks = punctuation(blocks)
    adjusted, to_paced, edits = edit_breaths(mono, onsets, breaks, clean(text), voice)
    stream = subprocess.run([FF, '-v','error','-nostdin','-f','f32le','-ar',str(RATE),'-ac','1','-i','pipe:0',
                             '-af', f'atempo={rate:g}', '-f','f32le','pipe:1'],
                            input=adjusted.astype('<f4').tobytes(), capture_output=True, check=True)
    paced = np.frombuffer(stream.stdout, '<f4').astype(float)
    measured = len(adjusted)/len(paced)
    original_pitch, new_pitch = pitch_hz(adjusted), pitch_hz(paced)
    if abs(measured-rate)>.006 or abs(12*np.log2(new_pitch/original_pitch))>.55:
        raise ValueError(f'{code} 请检查实际语速和音高 {measured:.3f}, {original_pitch:.1f}, {new_pitch:.1f}')
    onsets = np.array([to_paced(t) for t in onsets])
    paced, after_trim, residual = trim_paced_gaps(paced, onsets, breaks, voice['pause_review'])
    onsets = after_trim(onsets)
    frames = round(len(paced)*FPS/RATE)
    samples = frames*(RATE//FPS)
    paced = np.pad(paced, (0, max(0,samples-len(paced))))[:samples]
    aligned = stage / 'aligned'
    aligned.mkdir(exist_ok=True)
    boundaries = [0., *[after_trim(to_paced(t)) for t in block_starts[1:]], samples/RATE]
    local_files = []
    for i, (a,b) in enumerate(zip(boundaries, boundaries[1:])):
        check = aligned / f'p{i}.wav'
        pcm(check, paced[round(a*RATE):round(b*RATE)])
        local_files.append(check)
    asr_many(local_files)
    final_checks, at = [], 0
    for lines, start, check in zip(blocks, boundaries, local_files):
        score, local, _, differences, heard = align(lines, check)
        count = sum(len(clean(line)) for line in lines)
        if score >= .93:
            source_times = onsets[at:at+count]
            detected = local+start
            close = np.abs(source_times-detected)<.25
            onsets[at:at+count] = np.where(close, .65*detected+.35*source_times, source_times)
        final_checks.append(dict(score=round(score,4), heard=heard, differences=differences))
        at += count
    onsets = np.maximum.accumulate(onsets)
    pauses = inspect_pauses(paced, onsets, breaks, clean(text), voice['pause_review'])
    if any(p['seconds']>p['limit_seconds']+.07 for p in pauses):
        raise ValueError(f'{code} 成片人声仍有异常停顿 {pauses}')
    lines = [line for block in blocks for line in block]
    stops = np.cumsum([len(clean(line)) for line in lines])[:-1]
    bounds = [0, *[round((onsets[i]-.065)*FPS) for i in stops], frames]
    if len(set(bounds)) != len(bounds) or bounds != sorted(bounds):
        raise ValueError(f'{code} 字幕时间点重叠')
    cues = [dict(id=i,text=line,first=a,last=b,hook=i==0)
            for i,(line,a,b) in enumerate(zip(display_captions(lines),bounds,bounds[1:]))]
    pcm(stage/'narration.wav', paced)
    write_json(stage/'voice-check.json', dict(name=batch['voice'], profile=profile['id'], engine=batch['engine'],
               studio=source['studio'], model=source['model'], source_sha256=source['sha256'],
               requested_tempo=rate, measured_tempo=round(measured,5), pitch_before=round(original_pitch,2),
               pitch_after=round(new_pitch,2), edited_pauses=edits, trimmed_paced_gaps=residual,
               verified_pauses=pauses, word_times=onsets.tolist(),
               seconds=samples/RATE, source_takes=source_checks, final_blocks=final_checks,
               narration_sha256=digest(stage/'narration.wav')))
    write_json(stage/'cues.json', cues)
    print(f'{code} 人声和字幕已对齐，{samples/RATE:.2f} 秒，{len(cues)} 条。',flush=True)


if __name__ == '__main__':
    for episode_id in sys.argv[1:]:
        timeline(episode_id, load(ROOT/'制作规则.json'), record_missing=False)
