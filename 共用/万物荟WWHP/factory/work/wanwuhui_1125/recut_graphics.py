"""Small packaging diagrams above the existing single-line spoken captions."""
from PIL import Image, ImageDraw

from graphics import font

GREEN = '#17483D'
LEAF = '#54816D'
PAPER = '#FFF6E3'
SALMON = '#E9A785'
LINE = '#366354'


def carton(draw, x, y, s=1.0):
    def face(points, fill):
        coords = [(round(x+a*s), round(y+b*s)) for a,b in points]
        draw.polygon(coords, fill=fill)
        draw.line(coords+[coords[0]], fill=LINE, width=max(1, round(2*s)), joint='curve')

    face([(0,23),(84,32),(84,143),(0,125)], '#E1EBDD')
    face([(84,32),(121,13),(121,122),(84,143)], '#89AC94')
    face([(0,23),(40,3),(121,13),(84,32)], '#F7E6BD')
    face([(0,82),(84,94),(84,123),(0,107)], SALMON)
    draw.text((x+9*s,y+40*s),'品牌',font=font(round(24*s)),fill=GREEN,anchor='lt')


def bottle(draw, x, y):
    draw.rounded_rectangle((x+18,y,x+65,y+21),radius=4,fill=LEAF)
    draw.rounded_rectangle((x+10,y+18,x+74,y+108),radius=13,fill='#FDFBEC',outline=LINE,width=3)
    draw.rectangle((x+12,y+51,x+72,y+88),fill='#B8D2B8')
    draw.line((x+22,y+68,x+62,y+68),fill=GREEN,width=3)


def blanks(draw, x, y):
    for i in range(6):
        a=x+i*2
        b=y-i*10
        points=[(a,b+28),(a+110,b+42),(a+169,b+17),(a+61,b+3)]
        draw.polygon(points, fill='#B9CDB4' if i%2 else '#EEE0B9')
        draw.line(points+[points[0]],fill=LINE,width=3,joint='curve')
    draw.line((a+40,b+15,a+143,b+28),fill=LEAF,width=2)


def label(draw, xy, text, size, bold=True, color=GREEN):
    draw.text(xy, text, font=font(size,bold), fill=color, anchor='lt')


def packaging_panel(draw, kind):
    # With the screen-width subtitle below, the top insert leaves the working
    # hands, product and conveyor visible through the middle of a phone frame.
    draw.rounded_rectangle((65,163,772,379),radius=25,fill=PAPER,outline=GREEN,width=3)
    if kind in ('single','batch'):
        label(draw,(95,184),'试单配比',31,color=LEAF)
        count = '1' if kind=='single' else '300'
        bottle(draw,99,238)
        label(draw,(197,257),count+' 瓶',52)
        draw.line((374,285,441,285),fill=LEAF,width=5)
        draw.line((426,271,441,285,426,300),fill=LEAF,width=5,joint='curve')
        carton(draw,460,231,.84)
        label(draw,(585,257),count+' 盒',48)
        return
    draw.line((319,189,319,351),fill='#B7C8B1',width=2)
    if kind in ('stock','cost'):
        blanks(draw,105,282)
    else:
        carton(draw,131,192,1.1)
    label(draw,(351,195),'包材示意',30,color=LEAF)
    headline, detail = {
        'carton':('品牌彩盒','另核起印量'),
        'print':('起印数量','单位为盒'),
        'stock':('剩余彩盒','尚未用在成品上'),
        'cost':('余盒成本','数量 × 单盒价格'),
    }[kind]
    label(draw,(350,247),headline,52)
    label(draw,(353,320),detail,31,False)


def prepare(stage, approved, cards, illustrations):
    folder = stage/'graphics'
    folder.mkdir(exist_ok=True)
    for card in cards:
        idx=card['id']
        layer=Image.new('RGBA',(1080,1920))
        draw=ImageDraw.Draw(layer)
        if idx==0 or idx==cards[-1]['id']:
            draw.rounded_rectangle((65,150,426,221),radius=18,fill=PAPER,outline=GREEN,width=3)
            label(draw,(86,169),'万物荟',32)
            draw.line((204,166,204,205),fill=LEAF,width=2)
            label(draw,(227,170),'首单预算',30,False)
        if str(idx) in illustrations:
            packaging_panel(draw,illustrations[str(idx)])
        name=f'g{idx:02}.png'
        with Image.open(approved/'graphics'/name) as subtitle:
            layer.alpha_composite(subtitle)
        layer.save(folder/name,compress_level=2)
