import json
from pathlib import Path
from shutil import copyfile
from zipfile import ZIP_DEFLATED, ZipFile

from PIL import Image, ImageDraw, ImageFont, ImageOps

work = Path("work")
output = Path("outputs")
references = output / "药罐开场参考图"
references.mkdir(exist_ok=True)
sources = json.loads((work / "reference-sources.json").read_text(encoding="utf-8-sig"))
assert len(sources) == 12
sheet = Image.new("RGB", (1100, 990), "#f3f0ea")
draw = ImageDraw.Draw(sheet)
font_path = Path("F:/codex/万物荟/WWHP/tools/fonts/msyh.ttc")
title_font = ImageFont.truetype(str(font_path), 34)
caption_font = ImageFont.truetype(str(font_path), 20)
draw.text((27, 17), "12 个药罐开场参考图", fill="#252820", font=title_font)

assets = []
for index, (name, source) in enumerate(sources, start=1):
    path = references / f"{index:02d}-{name}.png"
    copyfile(source, path)
    with Image.open(path) as reference:
        reference.load()
        width, height = reference.size
        assert abs(width / height - 9 / 16) < 0.008, (index, reference.size)
        thumbnail = ImageOps.fit(reference.convert("RGB"), (143, 254), method=Image.Resampling.LANCZOS)
    col, row = (index - 1) % 6, (index - 1) // 6
    x, y = 28 + col * 178, 83 + row * 315
    sheet.paste(thumbnail, (x, y))
    draw.text((x, y + 264), f"{index:02d} {name}", fill="#252820", font=caption_font)
    assets.append(path)
sheet = sheet.crop((0, 0, 1100, 708))
sheet_path = output / "12个药罐开场-参考图总览.jpg"
sheet.save(sheet_path, quality=94, optimize=True)

prompt_path = output / "豆包提示词-12个药罐开场.txt"
prompts = prompt_path.read_text(encoding="utf-8-sig")
assert all(f"{index:02d}｜{name}" in prompts for index, (name, _) in enumerate(sources, start=1))
archive = output / "12个药罐开场-参考图和提示词.zip"
with ZipFile(archive, "w", ZIP_DEFLATED) as bundle:
    for asset in [prompt_path, sheet_path, *assets]:
        bundle.write(asset, asset.relative_to(output))
with ZipFile(archive) as bundle:
    assert len(bundle.namelist()) == 14
    assert bundle.testzip() is None
print("Verified 12 reference PNGs, 12 prompts, overview, and ZIP.")
