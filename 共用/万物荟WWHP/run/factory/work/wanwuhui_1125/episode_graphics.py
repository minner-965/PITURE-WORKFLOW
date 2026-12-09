"""Supporting illustrations use actual library imagery and retain one spoken caption."""
from caption_bridge import display_captions
from PIL import Image, ImageDraw

from graphics import Page, THEMES, font
from media_index import sample
from single_line import typeset

PAPER='#FFF8E9'
DARK='#243D38'
GREEN='#396959'
MUTE='#546862'
PALE='#DCEAE1'
TEAL='#25646D'
AMBER='#BB743D'


def text(d,x,y,s,size,color=DARK,bold=True):
    d.text((x,y),s,font=font(size,bold),fill=color,anchor='lt')


def panel(d,box):
    d.rounded_rectangle(box,radius=23,fill=PAPER,outline='#435E52',width=3)


def section(d,code):
    panel(d,(65,144,442,218))
    text(d,88,162,'万物荟',34)
    d.line((211,157,211,202),fill=MUTE,width=2)
    text(d,233,165,THEMES[code][0],29,MUTE)


def gel_picture(library):
    source=next(m for m in library['media'] if m['sha256'].startswith('4dac667fde84'))
    # This is the amber softgel photograph in the archive's dosage-form display.
    return sample(source['path'],3.15,'crop=460:199:4:695').convert('RGBA')


def sample_note(page,idx,photo):
    d=page.d
    if idx in (2,5):
        large=idx==5
        panel(d,(64,162,936 if large else 865,409 if large else 382))
        text(d,90,181,'剂型样品',30,GREEN)
        w,h=(412,178) if large else (322,140)
        thumb=photo.resize((w,h),Image.Resampling.LANCZOS)
        mask=Image.new('L',(w,h))
        ImageDraw.Draw(mask).rounded_rectangle((0,0,w-1,h-1),radius=16,fill=255)
        page.canvas.paste(thumb,(89,218),mask)
        x=533 if large else 451
        text(d,x,227,'看单粒大小' if large else '软胶囊',51)
        text(d,x+2,311,'用实样确认规格' if large else '样品形态',32,MUTE,False)
    elif idx in (4,9,12,15,16):
        title,detail={
            4:('成熟配方','先看原料清单'),9:('已有样品','标出想换的原料'),
            12:('改样沟通','样品与修改要求一起核对'),15:('有选品方向','从选样开始'),
            16:('有必改项','先确认这一项'),
        }[idx]
        panel(d,(64,156,738,320))
        d.rounded_rectangle((86,182,97,289),radius=5,fill=AMBER)
        text(d,125,179,title,43)
        text(d,128,249,detail,32,MUTE,False)


def bottle_outline(d,x,y,level,color):
    d.rounded_rectangle((x+23,y,x+77,y+15),radius=4,fill=TEAL)
    d.rounded_rectangle((x+8,y+16,x+92,y+140),radius=15,fill='#FAFCF3',outline=TEAL,width=3)
    d.rounded_rectangle((x+14,y+140-level,x+86,y+133),radius=7,fill=color)
    d.line((x+15,y+140-level,x+85,y+140-level),fill=TEAL,width=2)


def trial_note(page,idx):
    d=page.d
    if idx in (6,7):
        panel(d,(64,156,850,392))
        text(d,90,180,'装量示意',31,TEAL)
        text(d,90,236,'同为 60 粒',53)
        text(d,94,327,'同一瓶型',30,MUTE,False)
        bottle_outline(d,457,182,65,'#9CCBC0')
        bottle_outline(d,661,182,111,'#EFAC78')
        text(d,469,338,'小粒',29,TEAL);text(d,672,338,'大粒',29,AMBER)
    elif idx in (3,10,11,12,16,17):
        tag,detail={3:('目标装量','60 粒 / 瓶'),10:('实装','用定好的胶囊样'),11:('合盖检查','瓶盖下要有空间'),
                    12:('倒出测试','2 粒'),16:('贴标区','先定实物瓶型'),17:('贴标区','按实物量可贴宽度')}[idx]
        panel(d,(64,157,718,303))
        text(d,91,181,tag,32,TEAL)
        text(d,92,234,detail,42)
        if idx==12:
            for x in (419,540):
                d.rounded_rectangle((x,222,x+91,260),radius=19,fill='#E5B369',outline=TEAL,width=3)
                d.line((x+46,225,x+46,257),fill=TEAL,width=3)
        if idx>=16:
            d.line((502,219,662,219),fill=TEAL,width=4)
            for edge in (502,662):
                d.line((edge,202,edge,236),fill=TEAL,width=4)


def quotation_note(page,idx):
    d=page.d
    if idx in (1,2,3,5,6,9,13):
        active=0 if idx==1 else 1 if idx in (2,3) else 2 if idx in (5,6) else 3
        panel(d,(64,148,801,476))
        text(d,94,172,'给两家工厂的同一张表',38)
        for i,(name,field) in enumerate((('打样','改样联系人、寄样人'),('包装','定稿人、印稿版本'),('交货','交货点、后段费用')),1):
            y=234+(i-1)*77
            if active==i:
                d.rounded_rectangle((84,y-9,780,y+53),radius=12,fill=PALE)
                d.rounded_rectangle((86,y-5,94,y+49),radius=4,fill=GREEN)
            text(d,115,y+3,name,35,GREEN)
            text(d,258,y+6,field,30,DARK,False)
    elif idx in (14,15,17):
        panel(d,(64,156,804,329))
        text(d,93,180,'交货边界',32,GREEN)
        text(d,92,240,'交给货代',41,GREEN if idx==14 else DARK)
        d.line((300,266,414,266),fill=MUTE,width=3)
        d.polygon([(414,266),(403,259),(403,273)],fill=MUTE)
        text(d,446,240,'送到指定仓',41,GREEN if idx==15 else DARK)


def closing(page,code,second):
    d=page.d
    sections={
        '04':('选样前，先看你在哪一步', [('只有方向','看成熟配方，拿实样'),('已有样品','带上样品，写清要改哪一处')]),
        '05':('瓶装试样，记下两个结果', [('装 60 粒','盖子能否顺利合上？'),('倒 2 粒','从瓶口倒出是否顺手？')]),
        '06':('比总价前，把这三行对齐', [('打样','谁改样、谁寄样'),('包装','哪版印稿、谁确认'),('交货','交到哪里、后段谁付')]),
    }
    title,rows=sections[code]
    section(d,code)
    bottom=858 if len(rows)==2 else 951
    panel(d,(65,438,1009,bottom))
    text(d,105,481,title,51)
    d.line((107,569,955,569),fill='#B8CAB8',width=3)
    for j,(tag,detail) in enumerate(rows):
        if not second and j==len(rows)-1:
            continue
        y=618+j*101
        d.rounded_rectangle((99,y-12,324,y+50),radius=12,fill=PALE)
        text(d,119,y,tag,37,GREEN)
        text(d,353,y+2,detail,38,DARK,False)


def prepare(code,stage,cards,rules,library):
    folder=stage/'graphics';folder.mkdir(exist_ok=True)
    photo=gel_picture(library) if code=='04' else None
    layout=[]
    display_texts=display_captions([card.get('text', '') for card in cards])
    for card, display_text in zip(cards, display_texts):
        if not card.get('closing'):
            card={**card, 'text':display_text}
        page=Page(code);idx=card['id']
        if card.get('closing'):
            closing(page,code,card['closing']==2)
            page.canvas.save(folder/f'g{idx:02}.png',compress_level=2)
            layout.append(card)
            continue
        if idx==0:
            section(page.d,code)
        elif code=='04':
            sample_note(page,idx,photo)
        elif code=='05':
            trial_note(page,idx)
        else:
            quotation_note(page,idx)
        metrics=typeset(page,card,rules['captions'],normalized=True)
        layout.append(dict(**card,**{k:v for k,v in metrics.items() if k!='text'}))
        page.canvas.save(folder/f'g{idx:02}.png',compress_level=2)
    return layout
