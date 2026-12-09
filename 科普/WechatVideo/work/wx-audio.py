from array import array
from pathlib import Path
import math
import subprocess
import wave

root = Path('work/wx-video/assets')
ffmpeg = Path('work/hyperframes-tools/ffmpeg/bin/ffmpeg.exe').resolve()
rate = 24000
duration = 36.7
starts = [0.12, 6.0, 13.8, 20.6, 29.4]
sample_count = round(duration * rate)
voice_mix = array('h', [0]) * sample_count
for n, start in enumerate(starts, 1):
    pcm = subprocess.check_output([
        str(ffmpeg), '-v', 'error', '-i', str(root / f'voice-{n}.wav'),
        '-af', 'atempo=1.32,highpass=f=85', '-ac', '1', '-ar', str(rate), '-f', 's16le', '-',
    ])
    speech = array('h')
    speech.frombytes(pcm)
    offset = round(start * rate)
    voice_mix[offset:offset + len(speech)] = speech

omega = math.tau
chords = [(110, 164.81, 261.63), (98, 146.83, 246.94), (87.31, 130.81, 220), (98, 146.83, 233.08)]
for i in range(sample_count):
    t = i / rate
    chord_index = int(t / 4.6)
    phase = (t % 4.6) / 4.6
    chord = chords[chord_index % 4]
    pa = math.sin(math.pi * phase) ** .75
    bed = pa * (math.sin(omega * chord[0] * t) * .43 + math.sin(omega * chord[1] * t) * .24 + math.sin(omega * chord[2] * t) * .18)
    ping = 0.0
    for hit in (0.06, 5.8, 13.6, 20.4, 29.2):
        d = t - hit
        if 0 <= d < .65:
            ping = math.sin(omega * 587.33 * d) * math.exp(-8 * d) * min(1, d * 160) * .9
            break
    release = min(1, (duration - t) * .65)
    sample = int(voice_mix[i] * .88 + (bed * 470 + ping * 630) * release)
    voice_mix[i] = max(-32768, min(32767, sample))
with wave.open(str(root / 'narration.wav'), 'wb') as out:
    out.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
    out.writeframes(voice_mix.tobytes())

