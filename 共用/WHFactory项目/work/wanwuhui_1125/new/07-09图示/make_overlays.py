"""Render label proof, mobile thumbnail and replenishment form inserts."""
from factory_locations import BUNDLE
import json
import os
from pathlib import Path
import sys

from PIL import Image, ImageDraw, ImageFont, ImageOps

HERE = Path(__file__).resolve().parent
SERIES = HERE.parents[1]
sys.path.insert(0, str(SERIES))
from media_index import sample


def font(px, bold=False):
    face = 'msyhbd.ttc' if bold else 'msyh.ttc'
    return ImageFont.truetype(str((BUNDLE / 'runtime/fonts')/face), px)


INK = (28, 47, 49, 255)
PAPER = (255, 254, 250, 255)
ACCENT = (171, 77, 44, 255)


def background():
    return Image.new('RGBA', (1080, 1920), (0, 0, 0, 0))


def label_proofs():
    canvas = background()
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle((104, 425, 976, 755), radius=35, fill=(26, 46, 46, 247))
    draw.text((144, 463), '标签定稿示意', font=font(35, True), fill=PAPER, anchor='lm')
    for x, name in [(143, '甲'), (551, '乙')]:
        draw.rounded_rectangle((x, 511, x+386, 718), radius=21, fill=PAPER)
        draw.text((x+31, 555), '品名', fill=(73, 90, 89), font=font(28), anchor='lm')
        draw.line((x+31, 580, x+350, 580), fill=(214, 219, 213), width=2)
        draw.text((x+56, 645), '示例', font=font(63, True), fill=INK, anchor='lm')
        draw.text((x+222, 645), name, font=font(63, True), fill=INK, anchor='mm')
        draw.ellipse((x+174, 598, x+270, 696), outline=ACCENT, width=6)
    canvas.save(HERE/'07-标签校对.png', optimize=True)


def store_preview():
    canvas = background()
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle((182, 327, 898, 846), radius=57, fill=(25, 42, 44, 252))
    draw.rounded_rectangle((194, 340, 886, 834), radius=46, fill=PAPER)
    draw.rounded_rectangle((494, 355, 586, 364), radius=5, fill=(85, 96, 95))
    draw.text((243, 421), '店铺商品小图', fill=INK, font=font(34, True), anchor='lm')
    draw.text((835, 421), '示意', fill=(86, 101, 98), font=font(26), anchor='rm')
    draw.line((243, 459, 836, 459), fill=(213, 221, 216), width=2)
    library = json.loads((SERIES/'素材库索引.json').read_text('utf8'))['media']
    frames = [
        ('e306d63210', 8.1, (92, 388, 385, 624), '样片 A', 242),
        ('e55fc83f82', 4.5, (184, 433, 480, 670), '样片 B', 553),
    ]
    for key, ts, box, label, x in frames:
        source = next(row['path'] for row in library if row['sha256'].startswith(key))
        photo = sample(source, ts, 'scale=600:-2').crop(box)
        photo = ImageOps.fit(photo, (285, 229), method=Image.Resampling.LANCZOS)
        mask = Image.new('L', photo.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, 284, 228), radius=16, fill=255)
        canvas.paste(photo, (x, 487), mask)
        draw.text((x, 761), label, font=font(32), fill=INK, anchor='lm')
    draw.rounded_rectangle((492, 808, 588, 815), radius=4, fill=(104, 116, 113))
    canvas.save(HERE/'08-商品小图.png', optimize=True)


def restock_form():
    canvas = background()
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle((90, 312, 812, 655), radius=27, fill=PAPER, outline=(50,72,75), width=3)
    draw.rounded_rectangle((90,312,812,407), radius=27, fill=INK)
    draw.rectangle((92,372,810,407), fill=INK)
    draw.text((127,357), '补货表', font=font(43,True), anchor='lm', fill=PAPER)
    draw.text((766,358), '示意', font=font(30), anchor='rm', fill=PAPER)
    for y,label in [(478,'在产数量'),(578,'下次确认日期')]:
        draw.text((129,y),label,font=font(38),anchor='lm',fill=INK)
        draw.line((409,y+17,765,y+17),fill=(134,152,148),width=3)
    canvas.save(HERE/'09-补货表.png',optimize=True)


if __name__ == '__main__':
    label_proofs()
    store_preview()
    restock_form()
