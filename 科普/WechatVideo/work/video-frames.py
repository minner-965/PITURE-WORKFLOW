from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
import io
import subprocess

tools = Path('work/hyperframes-tools').resolve()
ffmpeg = tools / 'ffmpeg/bin/ffmpeg.exe'
inputs = Path('C:/Users/Administrator/Desktop/新建文件夹')
scene_times = {
    1: [0.3, 4, 9, 14, 19, 24, 30, 36, 41.5],
    2: [0.3, 8, 16, 27, 37, 49, 62, 76, 94],
    3: [0.3, 2.5, 5, 8, 11.5, 15, 19, 24, 28.5],
}
font = ImageFont.truetype('C:/Windows/Fonts/segoeui.ttf', 17)
for number, times in scene_times.items():
    board = Image.new('RGB', (880, 890), '#16202a')
    draw = ImageDraw.Draw(board)
    for index, second in enumerate(times):
        output = subprocess.check_output([
            str(ffmpeg), '-v', 'error', '-ss', str(second), '-i', str(inputs / f'{number}.mp4'),
            '-frames:v', '1', '-vf', 'scale=-2:260', '-c:v', 'png', '-f', 'image2pipe', '-',
        ])
        frame = Image.open(io.BytesIO(output)).convert('RGB')
        x = (index % 3) * 290 + (290 - frame.width) // 2
        y = (index // 3) * 294 + 8
        board.paste(frame, (x, y))
        draw.text((x, y + 262), f'{number}.mp4 / {second:.1f}s', font=font, fill='white')
    board.save(Path('work') / f'video-{number}-frames.jpg', quality=90)

