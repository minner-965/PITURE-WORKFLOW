"""Transparent, to-scale-for-phone editorial diagrams for factory episodes 10–12."""
from pathlib import Path
import sys

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from graphics import font

DEST = Path(__file__).resolve().parent / '10-12图示'
PAPER = '#FAF7ED'
INK = '#1C302A'
GREEN = '#386542'
MUTED = '#4D6159'
HAIR = '#B5C2B4'
PALE = '#E5EBDD'
OCHRE = '#98542D'


def label(draw, x, y, text, size, color=INK, bold=True):
    draw.text((x,y), text, font=font(size,bold), fill=color, anchor='lt')


def panel():
    image = Image.new('RGBA', (1080,1920))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((56,218,1023,595), radius=26, fill=PAPER, outline=HAIR, width=2)
    return image, draw


def save(image, name):
    DEST.mkdir(exist_ok=True)
    image.save(DEST / (name+'.png'), compress_level=6)


def quote(stage):
    image, draw = panel()
    label(draw,90,248,'蓝莓粉含量',44)
    label(draw,779,261,'报价示例',32,MUTED,False)
    draw.line((90,316,988,316), fill=HAIR, width=2)
    draw.line((516,346,516,543), fill=HAIR, width=2)
    for x, heading, unit, amount in [
        (90,'第一家','每粒','500 毫克'),
        (552,'第二家','每份' if stage!=3 else '折算到每粒','500 毫克' if stage!=3 else '250 毫克')
    ]:
        if x>90 and stage==1:
            continue
        label(draw,x,349,heading,33,MUTED,False)
        label(draw,x,407,unit,38,GREEN)
        label(draw,x,469,amount,63,INK)
    if stage==3:
        label(draw,552,541,'500 毫克 ÷ 2 粒',34,MUTED,False)
    save(image,('10-每粒','10-每份','10-折算')[stage-1])


def bottle(draw, x, y, scale=1., fill='#E7EDDF'):
    def box(a,b,c,d): return tuple(round(n) for n in (x+a*scale,y+b*scale,x+c*scale,y+d*scale))
    width = max(2,round(4*scale))
    draw.rounded_rectangle(box(19,0,69,18), radius=round(4*scale), fill=INK)
    draw.rectangle(box(26,16,62,30),fill=fill,outline=INK,width=width)
    draw.rounded_rectangle(box(0,26,88,159),radius=round(16*scale),fill=fill,outline=INK,width=width)
    draw.rounded_rectangle(box(11,62,77,112),radius=round(4*scale),fill='#C1D2B9')


def cartons():
    for tray in (False, True):
        image, draw = panel()
        label(draw,90,248,'瓶身滑出纸托' if tray else '箱角挤压',44)
        label(draw,776,261,'包装示意',32,MUTED,False)
        draw.line((90,316,988,316), fill=HAIR, width=2)
        if not tray:
            # Side sections. The dent meets the first bottle's lower left edge.
            for x, desc, safe in [(130,'箱角顶住瓶底',False),(594,'留出缓冲空间',True)]:
                xx=x+98 if safe else x+42
                bottle(draw,xx,340,.84)
                draw.line([(x,370),(x,435),(x+41,473),(x+246,473),(x+246,370)],
                          fill=INK,width=5,joint='curve')
                if safe:
                    draw.rounded_rectangle((x+19,435,x+88,461), radius=8, fill='#C6D9B9',outline=GREEN,width=3)
                    for k in (0,1,2,3):
                        draw.line((x+26+12*k,454,x+34+12*k,442), fill=GREEN,width=2)
                else:
                    draw.line([(x+2,435),(x+41,473),(x+62,473)],fill=OCHRE,width=8)
                label(draw,x+8,511,desc,36,GREEN if safe else INK)
        else:
            # Paper-tray top views with an offset bottle and a secured one.
            for x,desc,fixed in [(138,'瓶身偏出托位',False),(597,'按瓶身收紧托位',True)]:
                draw.rounded_rectangle((x,345,x+235,477),radius=12,fill='#E7DECA',outline=INK,width=4)
                cx,cy=x+117,411
                draw.ellipse((cx-49,cy-51,cx+49,cy+51),fill=PAPER,outline=GREEN,width=4)
                dx,dy=(0,0) if fixed else (68,-10)
                draw.ellipse((cx+dx-38,cy+dy-39,cx+dx+38,cy+dy+39),
                             fill='#C9D9BD',outline=INK,width=5)
                draw.ellipse((cx+dx-20,cy+dy-20,cx+dx+20,cy+dy+20),outline=GREEN,width=3)
                if fixed:
                    for edge in (-1,1):
                        draw.line((cx+edge*44,cy-18,cx+edge*40,cy+16), fill=GREEN,width=8)
                label(draw,x-6,511,desc,35,GREEN if fixed else INK)
        save(image,'11-纸托' if tray else '11-箱角')


def kit(draw,x,y):
    draw.rounded_rectangle((x,y+8,x+194,y+144),radius=13,fill='#D7CCB5',outline=INK,width=4)
    draw.rounded_rectangle((x+8,y+15,x+186,y+136),radius=9,fill='#F4EFDF',outline=HAIR,width=3)
    for offset in (29,110):
        bottle(draw,x+offset,y+20,.7)


def formats():
    image, draw = panel()
    label(draw,90,248,'直播间的双瓶装',44)
    label(draw,785,261,'组合示意',32,MUTED,False)
    draw.line((90,316,988,316),fill=HAIR,width=2)
    kit(draw,142,362)
    label(draw,420,369,'1 盒',55,GREEN)
    label(draw,420,461,'内装 2 瓶软胶囊',45)
    save(image,'12-双瓶')

    image, draw = panel()
    label(draw,90,248,'“这款”指哪一款？',44)
    label(draw,785,261,'组合示意',32,MUTED,False)
    draw.line((90,316,988,316),fill=HAIR,width=2)
    draw.line((513,342,513,555),fill=HAIR,width=2)
    bottle(draw,232,343,.92)
    kit(draw,665,340)
    label(draw,184,512,'单瓶软胶囊',37)
    label(draw,680,512,'双瓶礼盒',37,GREEN)
    save(image,'12-并排')

    image, draw = panel()
    label(draw,90,248,'双瓶礼盒的独家范围',44)
    draw.line((90,316,988,316),fill=HAIR,width=2)
    kit(draw,122,365)
    label(draw,397,365,'平台',33,MUTED,False)
    label(draw,577,352,'在哪个平台卖？',44)
    draw.line((396,427,983,427),fill=HAIR,width=2)
    label(draw,397,469,'期限',33,MUTED,False)
    label(draw,577,456,'卖到几月？',44,GREEN)
    save(image,'12-约定')


if __name__=='__main__':
    for step in (1,2,3):
        quote(step)
    cartons()
    formats()
