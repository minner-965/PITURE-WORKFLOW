from pathlib import Path
import io
import json
import os
import re
import subprocess
import sys
from zipfile import ZipFile

import numpy as np
from PIL import Image
from scipy import signal


build = Path(__file__).resolve().parent
project = build.parent / 'wx-redesign'
output = build.parent.parent / 'outputs' / '海外装瓶-新版'
ffmpeg = build.parent / 'hyperframes-tools/ffmpeg/bin/ffmpeg.exe'
ffprobe = ffmpeg.with_name('ffprobe.exe')
temporary = build / 'release.mp4'
attribution = ('Original arrangement using FluidR3 GM samples by Frank Wen and contributors '
               'via gleitz/midi-js-soundfonts. CC BY 3.0 https://creativecommons.org/licenses/by/3.0/ . '
               'Samples transposed, arranged and mixed.')
video_input = ['-i', sys.argv[1]] if len(sys.argv) > 1 else [
    '-framerate', '30', '-start_number', '0', '-i', str(build / 'capture/frame-%05d.jpg')]
if len(sys.argv) == 1:
    assert all((build / 'capture' / f'frame-{i:05d}.jpg').is_file() for i in range(1561))
video_codec = ['-c:v', 'copy'] if len(sys.argv) > 1 else [
    '-c:v', 'libx264', '-preset', 'fast', '-crf', '17', '-pix_fmt', 'yuv420p',
    '-vf', 'scale=in_range=pc:out_range=tv:out_color_matrix=bt709', '-colorspace', 'bt709',
    '-color_primaries', 'bt709', '-color_trc', 'bt709', '-color_range', 'tv']
subprocess.run([str(ffmpeg), '-v', 'error', '-y', *video_input, '-i', str(build / 'reference-mix.wav'),
                '-map', '0:v:0', '-map', '1:a:0', *video_codec, '-c:a', 'aac', '-b:a', '256k',
                '-movflags', '+faststart', '-metadata', 'title=海外装瓶，就算海外原产？', '-metadata',
                f'comment={attribution}', str(temporary)], check=True)

probe = json.loads(subprocess.check_output([str(ffprobe), '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(temporary)]))
video, audio = probe['streams']
assert (video['codec_name'], video['width'], video['height'], video['avg_frame_rate'], int(video['nb_frames'])) == ('h264', 1080, 1920, '30/1', 1561)
assert (audio['codec_name'], audio['channels'], audio['sample_rate']) == ('aac', 2, '48000')
assert abs(float(probe['format']['duration']) - 52.033333) < .05
subprocess.run([str(ffmpeg), '-v', 'error', '-xerror', '-i', str(temporary), '-f', 'null', '-'], check=True)


def samples(file):
    return np.frombuffer(subprocess.check_output([str(ffmpeg), '-v', 'error', '-i', str(file),
                         '-vn', '-ar', '16000', '-ac', '1', '-f', 'f32le', '-']), dtype='<f4')


def rms(x):
    return float(20 * np.log10(np.sqrt(np.mean(x*x)) + 1e-12))


stream = samples(temporary)
voice = samples(project / 'assets/audio/narration.wav')
music = samples(project / 'assets/audio/score.wav')
length = 96000
lag = int(np.argmax(signal.correlate(stream[:length], voice[:length], method='fft')) - (length-1))
assert abs(lag) < 96
start_stream, start_stems = max(0, lag), max(0, -lag)
size = min(len(stream) - start_stream, len(voice) - start_stems, len(music) - start_stems)
y = stream[start_stream:start_stream+size]
stems = np.column_stack((voice[start_stems:start_stems+size], music[start_stems:start_stems+size]))
measurements = []
for start, end in zip([0, 6.067, 18.8, 28.833, 41.033], [6.067, 18.8, 28.833, 41.033, 52.033]):
    segment = slice(int(start * 16000), int(end * 16000))
    x, target = stems[segment], y[segment]
    gains = np.linalg.lstsq(x, target, rcond=None)[0]
    assert np.all(np.abs(gains-1) < 0.12), gains
    speech_db, music_db = (rms(x[:, i] * gains[i]) for i in (0, 1))
    assert music_db > speech_db - 11.0, (speech_db, music_db)
    measurements.append({'start': start, 'end': end, 'gains': gains.tolist(),
                         'speech_rms_db': speech_db, 'music_rms_db': music_db, 'residual_rms_db': rms(x @ gains-target)})
assert np.corrcoef(y[2500:14500], stems[2500:14500, 1])[0, 1] > .97
assert np.corrcoef(y[-17000:-2000], stems[-17000:-2000, 1])[0, 1] > .97
loudness_run = subprocess.run([str(ffmpeg), '-hide_banner', '-nostats', '-i', str(temporary), '-vn', '-af',
                               'loudnorm=I=-16:TP=-1.2:LRA=8:print_format=json', '-f', 'null', '-'],
                              capture_output=True, text=True, encoding='utf-8', errors='replace', check=True)
loudness = json.loads(re.findall(r'\{[^{}]+\}', loudness_run.stderr)[-1])
assert float(loudness['input_tp']) < -0.5

sheet = Image.new('RGB', (1080, 384))
for i, timestamp in enumerate([3.5, 16.7, 25.5, 38, 47.8]):
    jpg = subprocess.check_output([str(ffmpeg), '-v', 'error', '-ss', str(timestamp), '-i', str(temporary),
                                  '-frames:v', '1', '-vf', 'scale=216:384', '-f', 'image2pipe', '-vcodec', 'png', '-'])
    sheet.paste(Image.open(io.BytesIO(jpg)).convert('RGB'), (i*216, 0))
sheet.save(build / 'verified-release-frames.jpg', quality=92)

with ZipFile(output / '海外装瓶-可编辑工程.zip') as archive:
    assert archive.testzip() is None
    assert archive.read('origin-film/index.html') == (project / 'index.html').read_bytes()
assert (output / '海外装瓶-中文字幕.srt').read_bytes() == (project / '中文字幕.srt').read_bytes()
independent_music = samples(output / '海外装瓶-独立配乐.mp3')
assert np.corrcoef(independent_music[:80000], music[:80000])[0, 1] > .97

report = {'duration': probe['format']['duration'], 'width': video['width'], 'height': video['height'],
          'fps': video['avg_frame_rate'], 'frames': video['nb_frames'], 'loudness': loudness,
          'audio_lag_samples': lag, 'scenes': measurements}
(build / 'release-qa.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
os.replace(temporary, output / '海外装瓶就算海外原产吗-竖屏.mp4')
print(json.dumps(report))
