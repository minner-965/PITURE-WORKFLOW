import json
from pathlib import Path
from shutil import copyfile
from zipfile import ZIP_DEFLATED, ZipFile

from PIL import Image, ImageDraw, ImageFont, ImageOps

deliverable = Path("outputs") / "药罐开场04-10"
sources = json.loads(Path("work/openings04-10.json").read_text(encoding="utf-8-sig"))
assert len(sources) == 7

sheet = Image.new("RGB", (1328, 410), "#f3f0ea")
draw = ImageDraw.Draw(sheet)
font = "F:/codex/万物荟/WWHP/tools/fonts/msyh.ttc"
draw.text((25, 15), "药罐开场 04–10｜差异化参考图", font=ImageFont.truetype(font, 32), fill="#24231e")
caption = ImageFont.truetype(font, 16)

assets = []
for index, (name, source) in enumerate(sources, start=4):
    path = deliverable / f"{index:02d}-{name}.png"
    copyfile(source, path)
    with Image.open(path) as reference:
        reference.load()
        width, height = reference.size
        assert abs(width / height - 9 / 16) < 0.008, (index, reference.size)
        thumbnail = ImageOps.fit(reference.convert("RGB"), (162, 288), method=Image.Resampling.LANCZOS)
    x = 24 + (index - 4) * 185
    sheet.paste(thumbnail, (x, 72))
    draw.text((x, 370), f"{index:02d} {name}", fill="#24231e", font=caption)
    assets.append(path)

overview = deliverable / "参考图总览-04至10.jpg"
sheet.save(overview, quality=94, optimize=True)
prompt_file = deliverable / "豆包提示词-04至10.txt"
prompts = prompt_file.read_text(encoding="utf-8-sig")
assert all(f"{index:02d}｜{name}" in prompts for index, (name, _) in enumerate(sources, start=4))
archive = deliverable / "药罐开场04-10-参考图和提示词.zip"
with ZipFile(archive, "w", ZIP_DEFLATED) as bundle:
    for asset in [prompt_file, overview, *assets]:
        bundle.write(asset, asset.name)
with ZipFile(archive) as bundle:
    assert len(bundle.namelist()) == 9
    assert bundle.testzip() is None
print("Verified 7 portrait PNGs, 7 numbered prompts, and ZIP.")
