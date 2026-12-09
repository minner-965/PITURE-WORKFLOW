"""Pace the isolated performance, keeping the music and factory shots at their own speeds."""
import hashlib
from pathlib import Path
import subprocess
import tempfile

import numpy as np
from scipy import signal

from brief import FILMS, LIB, ROOT, plain
from cut import FPS
from media_index import FF
from phrases import BLOCKS
from promo.remix import foreground_curve
from promo_balance import common_gain, db, read_wav, rms
from single_line import load
from sound import RATE, analyse, asr_many, locate, pcm, save


def reference_words(code, parents):
    """Locate each script character in the assembled performance and label the breaks."""
    sources = load(ROOT / code / 'voice-check.json')
    onsets, breaks = [], {}
    position = parent = 0
    for i, block in enumerate(FILMS[code]['blocks']):
        trace = load((ROOT / code / sources[i]['file']).with_suffix('.asr.json'))
        _, times, offsets, _, _ = locate(block, trace)
        for j, line in enumerate(block):
            first, last = offsets[j:j+2]
            onset = parents[parent]['voice_start']
            onsets.extend(onset + times[first:last] - times[first])
            parent += 1
        for char in BLOCKS[code][i]:
            if char.isalnum():
                position += 1
            elif char in '。！？?!':
                breaks[position] = 'sentence'
            elif char in '，、：；,;:|' and position not in breaks:
                breaks[position] = 'clause'
    if position != len(onsets):
        raise ValueError(f'{code}: word times do not cover the script')
    text = ''.join(ch for group in FILMS[code]['blocks'] for line in group for ch in plain(line) if ch.isalnum())
    return np.asarray(onsets), breaks, text


def inspect_pauses(voice, onsets, breaks, text, policy):
    step = RATE // 100
    size = len(voice) // step * step
    levels = np.sqrt(np.mean(voice[:size].reshape(-1, step) ** 2, axis=1))
    quiet = levels < .004
    intervals = np.flatnonzero(np.diff(np.r_[False, quiet, False])).reshape(-1, 2)
    result = []
    for begin, end in intervals:
        if begin == 0 or end == len(levels) or (end-begin)/100 < policy['inspect_from_seconds']:
            continue
        a, b = begin/100, end/100
        pos = int(np.searchsorted(onsets, (a+b)/2))
        kind = breaks.get(pos, 'within_phrase')
        result.append(dict(start=a, end=b, seconds=round(b-a,3), kind=kind,
                           context=text[max(0,pos-6):pos]+'｜'+text[pos:pos+6],
                           limit_seconds=policy['limits'][kind]))
    return result


def shorten_long_pauses(voice, onsets, breaks, text, rule):
    """Inspect all long quiet windows and edit their interiors according to meaning."""
    policy = rule['pause_review']
    report = inspect_pauses(voice, onsets, breaks, text, policy)
    cuts = []
    for gap in report:
        a, b = gap['start'], gap['end']
        if (b-a)/rule['tempo'] <= gap['limit_seconds']:
            continue
        keep = policy['targets'][gap['kind']] * rule['tempo']
        lo, hi = round((a + keep / 2) * RATE), round((b - keep / 2) * RATE)
        cuts.append((lo, hi))
        gap['removed_seconds'] = round((hi-lo)/RATE,3)
    original = voice.copy()
    fade = round(.005 * RATE)
    for lo, hi in cuts:
        original[lo-fade:lo] *= np.linspace(1, 0, fade)
        original[hi:hi+fade] *= np.linspace(0, 1, fade)
    edges = [0, *(x for pair in cuts for x in pair), len(voice)]
    joined = np.concatenate([original[a:b] for a,b in zip(edges[::2], edges[1::2])])
    return joined, [(a / RATE, b / RATE) for a, b in cuts], report


def pitch_hz(samples):
    """Median fundamental of periodic speech windows, independent of the tempo filter."""
    sr = RATE // 4
    y = signal.resample_poly(samples, 1, 4)
    size = round(.052 * sr)
    lag = np.arange(round(sr/390), round(sr/68)+1)
    values = []
    for start in range(0, len(y)-size, round(.02 * sr)):
        block = y[start:start+size]
        if rms(block) < .025:
            continue
        x = block - block.mean()
        energies = np.r_[0, np.cumsum(x*x)]
        corr = np.correlate(x, x, mode='full')[size-1+lag]
        corr /= np.sqrt(energies[size-lag] * (energies[-1]-energies[lag]) + 1e-16)
        peaks = signal.find_peaks(corr)[0]
        if not len(peaks) or np.max(corr[peaks]) < .76:
            continue
        best = next(int(p) for p in peaks if corr[p] >= .95 * np.max(corr[peaks]))
        left, middle, right = corr[best-1:best+2]
        offset = .5 * (left-right)/(left-2*middle+right) if left+right != 2*middle else 0
        values.append(sr / (lag[best] + offset))
    if len(values) < 100:
        raise ValueError('Too few stable voiced windows for pitch verification')
    return float(np.median(values))


def change_voice(code, stage, rules):
    rule = rules['voice']
    rate = rule['tempo']
    base = ROOT / code / 'narration.wav'
    reference = load(ROOT / 'promo' / code / 'verification.json')
    if hashlib.sha256(base.read_bytes()).hexdigest() != reference['voice_sha256']:
        raise ValueError(f'{code}: the baseline VoiceStudio stem has changed')
    if not rule['keep_pitch'] or rule['music_tempo'] != 1.0 or rate <= 0:
        raise ValueError('This cut expects pitch-preserving speech and original-speed music.')
    original = read_wav(base)
    parents = load(ROOT / code / 'cues.json')
    onsets, breaks, text = reference_words(code, parents)
    trimmed, cuts, before_pauses = shorten_long_pauses(original, onsets, breaks, text, rule)

    def mapped(t):
        return (t - sum(min(max(t-a, 0), b-a) for a,b in cuts)) / rate

    args = [FF, '-nostdin', '-v', 'error', '-f', 'f32le', '-ar', str(RATE), '-ac', '1', '-i', 'pipe:0',
            '-af', f'atempo={rate:.8g}', '-f', 'f32le', '-ar', str(RATE), '-ac', '1', 'pipe:1']
    raw = subprocess.run(args, input=trimmed.astype('<f4').tobytes(), capture_output=True, check=True).stdout
    paced = np.frombuffer(raw, '<f4').astype(np.float64)
    measured = len(trimmed) / len(paced)
    f0_before, f0_after = pitch_hz(trimmed), pitch_hz(paced)
    pitch_delta = float(12 * np.log2(f0_after / f0_before))
    if abs(measured-rate) > .003 or abs(pitch_delta) > .45:
        raise ValueError(f'{code}: measured tempo {measured:.4f}, pitch {pitch_delta:.3f} semitones')
    out_frames = round(mapped(len(original) / RATE) * FPS)
    samples = out_frames * (RATE // FPS)
    if abs(samples - len(paced)) > .065*RATE:
        raise ValueError(f'{code}: stretched audio exceeds picture rounding tolerance')
    paced = np.pad(paced, (0, max(0, samples-len(paced))))[:samples]
    pcm(stage / 'narration.wav', paced)
    quality = dict(voice=rule['profile_name'], source_voice_sha256=reference['voice_sha256'],
                   requested_tempo=rate, measured_tempo=round(measured,5), before_pitch_hz=round(f0_before,2),
                   after_pitch_hz=round(f0_after,2), pitch_shift_semitones=round(pitch_delta,3),
                   removed_quiet_intervals=cuts, source_pause_check=before_pauses, seconds=out_frames/FPS)
    return original, paced, mapped, quality


def spoken_onsets(code, paced, mapped, events, parents):
    """Cross-check the actual paced WAV in short blocks with the local Chinese recognizer."""
    starts = np.cumsum([0] + [len(b) for b in FILMS[code]['blocks']])
    anchors = [mapped(parents[i]['start']) for i in starts[:-1]] + [len(paced)/RATE]
    speech, checks, all_words = [], [], []
    with tempfile.TemporaryDirectory(prefix='wanwuhui-voice-') as directory:
        clips = []
        for i, (a,b) in enumerate(zip(anchors, anchors[1:])):
            lo, hi = max(0, round((a-.10)*RATE)), min(len(paced), round((b+.08)*RATE))
            path = Path(directory) / f'block{i}.wav'
            pcm(path, paced[lo:hi])
            clips.append((path, lo/RATE))
        asr_many([path for path, _ in clips])
        for i, (path, start) in enumerate(clips):
            lines = BLOCKS[code][i].split('|')
            score, times, offsets, diffs, heard = locate(lines, load(path.with_suffix('.asr.json')))
            if score < .90:
                raise ValueError(f'{code}: paced voice needs review in paragraph {i+1}: {heard}')
            all_words.extend((start+times).tolist())
            for j in range(len(lines)):
                voiced = round(start + float(times[offsets[j]]), 3)
                predicted = mapped(events[len(speech)]['onset'])
                # Source alignments disambiguate the occasional homophone or clipped ASR onset.
                onset = voiced if abs(voiced-predicted) <= .26 else predicted
                speech.append(dict(onset=round(onset,3), asr_onset=voiced, predicted_onset=round(predicted,3)))
            checks.append(dict(paragraph=i+1, phonetic_similarity=round(score,4), heard=heard, differences=diffs))
    if len(speech) != len(events):
        raise ValueError(f'{code}: missing spoken phrases')
    return speech, checks, np.asarray(all_words)


def picture_and_subtitles(code, stage, cards, mapped, speech, frames):
    baseline = load(stage / 'phrases.json')
    marks = {e['first']: (0 if i == 0 else round((s['onset']-.065)*FPS))
             for i, (e,s) in enumerate(zip(baseline, speech))}
    marks[cards[-1]['last']] = frames
    shots = load(ROOT / code / 'cutplan.json')
    # The baked opening uses a different subtitle area. Keep the hook transition
    # within the original shot handles, including an edit requested at 1.0x.
    hook_end = shots[0]['last']
    if hook_end in marks and baseline[0]['hook']:
        remaining = shots[-1]['last'] - hook_end
        marks[hook_end] = int(np.clip(marks[hook_end], max(1, frames-remaining),
                                      min(hook_end, frames-len(shots)+1)))
    def when(n):
        return marks.get(n, round(mapped(n/FPS)*FPS))
    timeline = [dict(c, first=when(c['first']), last=when(c['last'])) for c in cards]
    phrases = [dict(e, **{k:s[k] for k in ('onset','asr_onset','predicted_onset')},
                    first=when(e['first']), last=when(e['last'])) for e,s in zip(baseline, speech)]
    if any(c['last'] <= c['first'] for c in timeline) or any(e['last']-e['first'] < .55*FPS for e in phrases):
        raise ValueError(f'{code}: invalid paced subtitle schedule')
    spans = []
    capacity = sum(s['last']-s['first'] for s in shots)
    start = 0
    for i, shot in enumerate(shots):
        a, b = shot['first'], shot['last']
        capacity -= b-a
        # Captions follow the actor exactly. Adjacent shots can absorb a few
        # frames of difference without slowing their action or duplicating frames.
        low, high = max(start+1, frames-capacity), min(start+b-a, frames-(len(shots)-i-1))
        end = int(np.clip(when(b), low, high))
        length = end - start
        if low > high or (i == 0 and end != when(b)):
            raise ValueError(f'{code}: shot {shot["id"]} cannot play at original speed for {length} frames')
        # Find one continuous source excerpt closest to where the matching words were
        # spoken. Only shot boundaries jump. Movement inside each excerpt stays at 25 fps.
        xs = np.arange(a, b)
        ys = np.array([mapped(int(x)/FPS)*FPS for x in xs])
        target = np.arange(start, end)
        ideal = np.interp(target+.5, ys, xs)
        offset = round(float(np.median(ideal - np.arange(length))))
        first = int(np.clip(offset, a, b-length))
        spans.append([first, first+length])
        start = end
    if sum(b-a for a,b in spans) != frames:
        raise ValueError(f'{code}: paced picture duration mismatch')
    save(stage / 'phrases.json', phrases)
    save(stage / 'layout.json', timeline)
    save(stage / 'source_spans.json', spans)
    return timeline, spans


def program_stems(code, original, paced, rules):
    rule = rules['music']
    ref = load(ROOT / 'promo' / code / 'verification.json')
    music_path = Path(ref['source'])
    # 归档复现：只使用原片凭证记录的音轨；新片走 MixCut 动态选曲。
    if not music_path.is_file():
        raise ValueError(f'{code}: 归档复现所记录的原配乐不可用；新片请使用 MixCut')
    # Match the prior actor level from the dry source and approved stereo master.
    master = read_wav(ROOT / 'production' / code / 'mix.wav').mean(axis=1)
    gain = float(np.dot(original, master) / np.dot(original, original))
    envelope = foreground_curve(paced)
    talking = envelope > .65
    dry_level = rms(original[foreground_curve(original) > .65]) * gain
    voice = paced * (dry_level / rms(paced[talking]))
    # This is the EQ'd, original-speed excerpt before ducking or master gain.
    music = read_wav(ROOT / 'promo' / code / 'arranged.wav')[:len(paced)].copy()
    if len(music) != len(paced):
        raise ValueError(f'{code}: approved excerpt is too short')
    envelope = 10 ** (-5.35 * envelope / 20)
    intro, outro = round(.13 * RATE), round(min(1.45, 2.25*60/ref['bpm']) * RATE)
    envelope[:intro] *= np.sin(np.linspace(0, np.pi/2, intro))
    envelope[-outro:] *= np.sin(np.linspace(np.pi/2, 0, outro))**1.35
    music *= envelope[:, None]
    music *= rms(voice[talking]) / (rms(music[talking]) * 10**(rule['speaking_margin_target_db']/20))
    return voice, music, talking, ref


def mix_paced(code, stage, original, paced, rules):
    rule = rules['music']
    prior = load(ROOT / 'production' / code / 'delivery.json')
    voice, music, talking, ref = program_stems(code, original, paced, rules)
    from promo_balance import master_stems
    stats=master_stems(stage,voice,music,talking,rule)
    return dict(voice=rules['voice']['profile_name'], music=ref['source'], music_start=ref['source_start'],
                bpm=ref['bpm'], music_tempo=1.0, new_margin_db=stats['speaking_margin_db'], wav_loudness=analyse(stage/'mix.wav'), **stats)


def verify_encoded_pauses(code, stage, delivered, rules):
    """Check audible pause lengths after AAC export, with the known music bus subtracted."""
    quality = load(stage/'tempo.json')
    original = read_wav(ROOT/code/'narration.wav')
    paced = read_wav(stage/'narration.wav')
    actor, music, _, _ = program_stems(code, original, paced, rules)
    curve = common_gain(actor[:,None] + music, read_wav(stage/'mix.wav'))
    n = min(len(curve), len(delivered))
    recovered = (delivered[:n] - music[:n]*curve[:n,None]).mean(axis=1)
    corr = float(np.corrcoef(recovered[::4], (actor[:n]*curve[:n])[::4])[0,1])
    if corr < .995:
        raise ValueError(f'{code}: exported voice differs from the checked performance')
    onsets, breaks, text = reference_words(code, load(ROOT/code/'cues.json'))
    for a, b in quality['removed_quiet_intervals'][::-1]:
        onsets -= np.clip(onsets-a, 0, b-a)
    onsets /= quality['requested_tempo']
    gaps = inspect_pauses(recovered, onsets, breaks, text, rules['voice']['pause_review'])
    suspect = [g for g in gaps if g['seconds'] > g['limit_seconds']+.065]
    if suspect:
        raise ValueError(f'{code}: review these final MP4 pauses: {suspect}')
    return dict(checked_gaps=gaps, longest_internal_pause_seconds=max((g['seconds'] for g in gaps), default=0),
                decoded_voice_correlation=round(corr,6))


def retime(code, stage, cards, rules):
    original, paced, mapped, quality = change_voice(code, stage, rules)
    parents = load(ROOT/code/'cues.json')
    speech, checks, words = spoken_onsets(code, paced, mapped, load(stage/'phrases.json'), parents)
    quality['speech_checks'] = checks
    _, breaks, text = reference_words(code, parents)
    final_pauses = inspect_pauses(paced, words, breaks, text, rules['voice']['pause_review'])
    quality['final_pause_check'] = final_pauses
    suspect = [g for g in final_pauses if g['seconds'] > g['limit_seconds']+.065]
    if suspect:
        save(stage/'pause-review.json',dict(source=quality['source_pause_check'],final=final_pauses))
        raise ValueError(f'{code}: listen to remaining out-of-place pauses before publishing: {suspect}')
    timeline, spans = picture_and_subtitles(code, stage, cards, mapped, speech, round(len(paced)*FPS/RATE))
    save(stage / 'tempo.json', quality)
    balance = mix_paced(code, stage, original, paced, rules)
    save(stage / 'balance.json', balance)
    print('Paced', code, quality['measured_tempo'], quality['seconds'], 's, speech above music',
          balance['new_margin_db'], 'dB', flush=True)
    return timeline, spans
