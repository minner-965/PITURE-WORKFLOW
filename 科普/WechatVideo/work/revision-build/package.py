from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import json
import re
import shutil
import subprocess

root=Path('work/wx-redesign')
out=Path('outputs/海外装瓶-新版')
out.mkdir(exist_ok=True)
files=[root/'index.html',root/'hyperframes.json',root/'timing.json',root/'中文字幕.srt',root/'README.md']
files.extend(sorted((root/'assets').rglob('*')))
files.extend(sorted((root/'compositions').glob('*.html')))
files=[p for p in files if p.is_file()]
for html in [root/'index.html',*(root/'compositions').glob('*.html')]:
    source=html.read_text(encoding='utf-8')
    for dest in re.findall(r'(?:src="|url\(")(assets/[^"]+)',source):
        if not (root/dest).is_file():raise FileNotFoundError(dest)
target=out/'海外装瓶-可编辑工程.zip'
with ZipFile(target,'w',ZIP_DEFLATED,compresslevel=6) as z:
    for p in files:
        z.write(p, (Path('origin-film')/p.relative_to(root)).as_posix())
with ZipFile(target) as z:
    assert z.testzip() is None
shutil.copyfile(root/'中文字幕.srt',out/'海外装瓶-中文字幕.srt')
ffmpeg=Path('work/hyperframes-tools/ffmpeg/bin/ffmpeg.exe').resolve()
comment='Original arrangement. FluidR3 GM soundfont by Frank Wen and contributors, via gleitz/midi-js-soundfonts. CC BY 3.0 https://creativecommons.org/licenses/by/3.0/ . Samples transposed, arranged and mixed.'
subprocess.run([str(ffmpeg),'-v','error','-y','-i',str(root/'assets/audio/score.wav'),'-c:a','libmp3lame','-q:a','1','-metadata','title=海外装瓶｜原创配乐','-metadata','comment='+comment,str(out/'海外装瓶-独立配乐.mp3')],check=True)
print(f'{len(files)} verified project files and music/subtitle exports')

