from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

root = Path(__file__).resolve().parent
font = ImageFont.truetype("C:/Windows/Fonts/consola.ttf", 16)
bands = {"01": (.727, .829), "02": (.643, .720), "03": (.655, .770), "04": (.603, .764)}
for code, (top, bottom) in bands.items():
    fs = sorted((root / ("frames" + code)).glob("*.jpg"))
    with Image.open(fs[0]) as im:
        w, h = im.size
    wid = 455
    ht = round((bottom-top)*h*wid/w)
    # Each row preserves the video frame's cropped subtitle(s) and sampled time.
    row_h = ht + 3
    nrows = 16 if code == "04" else 18
    for step in [2]:
        sel = list(range(0, len(fs), step))
        for start in range(0, len(sel), 2*nrows):
            sheet = Image.new("RGB", (2*(wid+53), nrows*row_h), "#1e2026")
            draw = ImageDraw.Draw(sheet)
            for j, idx in enumerate(sel[start:start+2*nrows]):
                with Image.open(fs[idx]) as im:
                    crop = im.crop((0, round(top*h), w, round(bottom*h)))
                    crop = crop.resize((wid,ht), Image.Resampling.LANCZOS)
                x, y = j//nrows*(wid+53), j%nrows*row_h
                draw.text((x+2,y+ht//2-9), f"{idx*.4:05.1f}",font=font,fill="white")
                sheet.paste(crop,(x+53,y))
            sheet.save(root / f"sub{code}-{1+start//(2*nrows):02d}.jpg", quality=91)
