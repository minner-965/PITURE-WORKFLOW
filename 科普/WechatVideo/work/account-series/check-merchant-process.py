from pathlib import Path
from PIL import Image
from io import BytesIO
from hashlib import sha256
import json
import subprocess

folder = Path(__file__).resolve().parent
out = folder.parents[1] / 'outputs' / '公众号系列'
media = folder.parent / 'hyperframes-tools' / 'ffmpeg' / 'bin'
ffmpeg = str(media / 'ffmpeg.exe')
video = out / '进口补剂商家的五项自查-流程演示版.mp4'
probe = json.loads(subprocess.check_output([str(media / 'ffprobe.exe'), '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(video)]))
picture, sound = probe['streams']
assert (picture['codec_name'], picture['width'], picture['height'], picture['avg_frame_rate']) == ('h264', 1080, 1920, '30/1')
assert sound['codec_name'] == 'aac' and int(sound['channels']) == 2
assert abs(float(probe['format']['duration']) - 38.766667) < .05
subprocess.run([ffmpeg, '-v', 'error', '-xerror', '-i', str(video), '-f', 'null', '-'], check=True)
shots = list((folder / 'merchant-process').glob('shot-*.jpg'))
assert len(shots) == len({sha256(f.read_bytes()).hexdigest() for f in shots}) == 6

def audio_hash(file):
    return subprocess.check_output([ffmpeg, '-v', 'error', '-i', str(file), '-map', '0:a:0', '-c', 'copy', '-f', 'hash', '-'])

# Timing and audio mix were frozen at the original edit, so narrowly verify that the soundtrack survives the re-render.
assert audio_hash(video) == audio_hash(out / '进口补剂商家的五项自查.mp4')
sheet = Image.new('RGB', (1080, 320))
for number, sec in enumerate([2.6, 8.9, 14.2, 21.8, 28.2, 34.5]):
    png = subprocess.check_output([ffmpeg, '-v', 'error', '-ss', str(sec), '-i', str(video), '-frames:v', '1', '-vf', 'scale=180:320', '-f', 'image2pipe', '-vcodec', 'png', '-'])
    sheet.paste(Image.open(BytesIO(png)).convert('RGB'), (180 * number, 0))
sheet.save(folder / 'merchant-process-check.jpg', quality=93)
print('6 unique images, 1080x1920 30fps, original stereo soundtrack verified.')
