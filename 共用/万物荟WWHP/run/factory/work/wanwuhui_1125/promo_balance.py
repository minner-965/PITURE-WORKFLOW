"""Balance Yangping and the approved promotional bed from separate sources."""
import hashlib
import json
import math
from pathlib import Path
import subprocess

import numpy as np
from scipy.io import wavfile

from brief import FILMS, LIB, ROOT
from media_index import FF
from promo.remix import foreground_curve
from sound import RATE, analyse, save
from music_authority import music_balance, master_stems


def db(ratio):
    return 20 * math.log10(max(1e-12, ratio))


def rms(x):
    return math.sqrt(float(np.mean(np.square(x), dtype=np.float64)))


def read_wav(path):
    rate, samples = wavfile.read(path)
    if rate != RATE or samples.dtype != np.int16:
        raise ValueError(f'Expected 48 kHz PCM16 in {path}')
    return samples.astype(np.float64) / 32768


def common_gain(before, after):
    # The stereo-linked limiter uses the same gain for both channels. Recover its
    # gain from actual PCM and interpolate where PCM quantisation dominates.
    if before.shape != after.shape:
        raise ValueError(f'Master length mismatch: {before.shape} vs {after.shape}')
    power = np.einsum('ij,ij->i', before, before)
    active = np.flatnonzero(power > 1e-5)
    projection = np.einsum('ij,ij->i', before, after)
    gain = np.interp(np.arange(len(power)), active, projection[active] / power[active])
    error = rms(after - before * gain[:, None]) / rms(after)
    if db(error) > -57:
        raise ValueError(f'Master cannot be transparently split into stems: {db(error):.1f} dB')
    return gain


def remix(code, stage, rules):
    music_rule = rules['music']
    reference = ROOT / 'promo' / code
    report = json.loads((reference / 'verification.json').read_text(encoding='utf-8'))
    music_file = Path(report['source'])
    # 归档复现仅使用原片凭证中的原音轨。
    if not music_file.is_file():
        raise ValueError(f'{code}: 归档原配乐不可用；新片请使用 MixCut')
    narration = ROOT / code / 'narration.wav'
    if hashlib.sha256(narration.read_bytes()).hexdigest() != report['voice_sha256']:
        raise ValueError(f'{code}: saved narration changed')
    voice = read_wav(narration)
    old_pcm = read_wav(reference / 'mix.wav')
    old_sum = np.fromfile(reference / 'sum.f32', '<f4').reshape(-1, 2).astype(np.float64)
    if len(voice) != RATE * FILMS[code]['seconds'] or old_sum.shape != (len(voice), 2):
        raise ValueError(f'{code}: stem durations do not match')
    # This dry reference and the archived sum precede ALL limiting and mastering.
    # Apply the previous master curve to each original stem, then rebalance once.
    dry_pre = voice * 10 ** ((-16.2 - float(analyse(narration)['input_i'])) / 20)
    old_curve = common_gain(old_sum, old_pcm)
    old_voice = dry_pre * old_curve
    old_bed = (old_sum - dry_pre[:, None]) * old_curve[:, None]
    talking = foreground_curve(voice) > .65
    voice_gain = 10 ** (music_rule['voice_delta_db'] / 20)
    target, tolerance = music_balance()
    bed_gain = rms(old_voice[talking]) * voice_gain / (rms(old_bed[talking]) * 10 ** (target / 20))
    result = master_stems(stage, old_voice * voice_gain, old_bed * bed_gain, talking)
    result.update(voice=rules['voice']['profile_name'], source_voice_sha256=report['voice_sha256'],
                  music=str(music_file), music_start=report['source_start'], bpm=report['bpm'],
                  new_margin_db=result['speaking_margin_db'], wav_loudness=analyse(stage / 'mix.wav'))
    save(stage / 'balance.json', result)
    return result
