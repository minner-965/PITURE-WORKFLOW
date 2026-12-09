from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

root = Path('work/wx-video')
paths = [root / name for name in ('index.html', 'hyperframes.json', 'README.md', 'voice.json', 'captions.srt')]
paths.extend(sorted((root / 'compositions').glob('*.html')))
paths.extend(root / 'assets' / n for n in ('gsap.min.js', 'voiceover.wav', 'bgm.wav', 'fonts/noto-sans-sc.woff2', 'fonts/OFL.txt'))
target = Path('outputs/跨境保健品半成品-HyperFrames工程.zip')
with ZipFile(target, 'w', ZIP_DEFLATED) as archive:
    for file in paths:
        archive.write(file, (Path('hyperframes-wx-video') / file.relative_to(root)).as_posix())
with ZipFile(target) as archive:
    assert archive.testzip() is None
    print(f'{len(archive.namelist())} verified files, {target.stat().st_size:,} bytes')


