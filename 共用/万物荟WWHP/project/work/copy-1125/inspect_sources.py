import json
import os
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

root = Path(__file__).resolve().parent
ffmpeg = Path(os.environ["LOCALAPPDATA"]) / "Programs/MixCut/bin/ffmpeg.exe"
src = Path("C:/Users/Administrator/xwechat_files/wxid_9bsemgr1zrzc12_12ed/msg/video/2026-11")
sources = [
    ("01", "ce115683ae1c66b2f50336f730716963", 62.533),
    ("02", "8024f73c35117c35bc9fc061de05f053", 205.846),
    ("03", "a1d2fc3705493763ba60a09ead31bb86", 25.913),
    ("04", "5d3f5bf68b027ed2b778f4cbea561088", 40.000),
]
for code, name, duration in sources:
    out = root / ("frames" + code)
    out.mkdir(exist_ok=True)
    subprocess.run(
        [str(ffmpeg), "-v", "error", "-nostdin", "-threads", "1", "-y", "-i",
         str(src / (name + ".mp4")), "-vf", "fps=2.5", "-q:v", "3",
         "-threads", "1", "-start_number", "0", str(out / "%04d.jpg")], check=True
    )
    images = sorted(out.glob("*.jpg"))
    thumbs = Image.new("RGB", (880, 820), "#222222")
    draw = ImageDraw.Draw(thumbs)
    for ix, relative in enumerate([0.0, .07, .19, .33, .48, .66, .81, .96]):
        idx = min(len(images)-1, int(duration * relative * 2.5))
        with Image.open(images[idx]) as im:
            tile = ImageOps.contain(im, (220, 388))
        x, y = (ix % 4) * 220, (ix // 4) * 410
        thumbs.paste(tile, (x, y))
        draw.text((x+3, y+389), f"{code}   {idx/2.5:.1f}s", fill="white")
    thumbs.save(root / f"overview{code}.jpg", quality=91)
    print(code, len(images), flush=True)
(root / "sources.json").write_text(json.dumps(sources), encoding="utf-8")
