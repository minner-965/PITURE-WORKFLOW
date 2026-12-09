from factory_locations import BUNDLE

from caption_bridge import display_captions

import json
import re
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from brief import FILMS, ROOT

W,H=1080,1920
THEMES={'01':('产品打样','#FFDC89',(37,41,30,238)),
        '02':('产地核对','#97E1DD',(17,39,45,239)),
        '03':('首单预算','#FFC497',(47,33,35,240)),
        '04':('配方选样','#FFD790',(54,42,28,240)),
        '05':('胶囊试装','#A2E2E5',(24,47,51,240)),
        '06':('工厂比价','#C5E5AF',(31,47,36,240)),
        '07':('换单贴标','#FFCF87',(48,37,26,240)),
        '08':('片剂打样','#B0E2D8',(26,45,43,240)),
        '09':('直播备货','#A8DAEE',(26,42,50,240))}
WORD={'01':['先冲一杯','味道要淡一点','入口太甜','嘴里还甜','同一杯','什么杯子','小杯','办公室的大杯','成熟配方','调甜味','每条装多少'],
      '02':['香港发货','在哪儿生产','香港仓库','谁发货','谁生产','生产地址','港产','产地文件','香港产地来源证','货物描述','填产地'],
      '03':['几千瓶','起订量','成品','彩盒','三百瓶','一瓶配一个盒','三百个','空盒子','分开核','多少瓶','多少个','多少钱','下次补货','两笔账'],
      '04':['没有配方','自己的牌子','软胶囊','成熟配方','原料清单','一粒有多大','品牌包装','换掉一种原料','打样','选样','非改不可'],
      '05':['六十粒','硬胶囊','胶囊样','高出一截','实装','顶住','两粒','瓶口','设计师','多宽','量一下实物'],
      '06':['一站式','三行','打样','包装','印稿','交货','香港生产','出货资料','货代','指定仓','谁付钱','总价'],
      '07':['机器停了','换单','黑瓶','黑盖','一个字','半卷旧标','生产单','两张标签定稿','看错','第一瓶','品名'],
      '08':['三秒','圆片','小三角','商品小图','圆角','片剂打样','三角的轮廓','现有模具','尺寸','开模'],
      '09':['有货','多少瓶','原料','生产','白瓶','标签','成品','这张单','这版包装','交货日','上库存','补货表']}
WHITE='#FFFDFA'; MUTED='#D1DADC'

@lru_cache(maxsize=60)
def font(size,bold=True):
    return ImageFont.truetype(str(BUNDLE / 'runtime/fonts')+'/' +('msyhbd.ttc' if bold else 'msyh.ttc'),size)

def trim(s):
    return s.rstrip('，。、；：')

class Page:
    def __init__(self,code):
        self.code=code
        self.topic,self.accent,self.dark=THEMES[code]
        self.canvas=Image.new('RGBA',(W,H))
        self.d=ImageDraw.Draw(self.canvas)
        self.boxes=[]

    def text(self,x,y,s,size,color=WHITE,bold=True,kind='label'):
        f=font(size,bold)
        self.d.text((int(x),int(y)),s,font=f,fill=color,anchor='lt')
        a,b,c,d=self.d.textbbox((int(x),int(y)),s,font=f,anchor='lt')
        self.boxes.append([kind,s,a,b,c,d])
        if not(58<=a<c<=946 and 100<=b<d<=1610):
            raise ValueError(f'Text outside the phone safe area: {s} {(a,b,c,d)}')
        return f.getlength(s)

    def card(self,xy):
        self.d.rounded_rectangle(xy,radius=24,fill=self.dark,outline=(255,255,255,48),width=2)

    def line(self,xy,fill=None,width=3):
        self.d.line(xy,fill=fill or self.accent,width=width,joint='curve')

    def gradient(self):
        alpha=np.zeros(H,dtype='uint8')
        stops=[(0,21),(450,0),(1010,0),(1180,22),(1435,123),(1750,159),(1919,154)]
        alpha[:]=np.interp(np.arange(H),[p[0] for p in stops],[p[1] for p in stops])
        strip=Image.new('RGBA',(1,H),(11,17,18)); strip.putalpha(Image.fromarray(alpha.reshape(H,1)))
        self.canvas.alpha_composite(strip.resize((W,H)))

    def rich(self,x,y,s,size):
        pattern='('+ '|'.join(sorted(map(re.escape,WORD[self.code]),key=len,reverse=True))+')'
        for part in re.split(pattern,s):
            if part: x+=self.text(x,y,part,size,self.accent if part in WORD[self.code] else WHITE,kind='subtitle')

    def title(self,cue):
        self.gradient()
        if self.code=='01':
            # Use the archive's actual powder photo and glass, in one picture.
            from media_index import asset,sample
            crop=sample(asset('8d5f9684a05e'),5.35,'crop=482:166:228:1014,scale=453:156:flags=lanczos').convert('RGBA')
            mask=Image.new('L',crop.size);ImageDraw.Draw(mask).rounded_rectangle((0,0,452,155),radius=17,fill=255)
            crop.putalpha(mask);self.canvas.alpha_composite(crop,(77,209))
            self.d.rounded_rectangle((92,223,193,273),radius=10,fill=self.dark)
            self.text(108,233,'粉剂',32,self.accent)
        tag='万物荟  /  '+self.topic
        tw=int(font(34).getlength(tag))+46
        self.d.rounded_rectangle((77,1110,77+tw,1170),radius=16,fill=self.dark)
        self.text(100,1124,tag,34,self.accent)

        lines=cue['lines'] if self.code!='03' else ['首单就得压','几千瓶吗？']
        size=77
        while max(font(size).getlength(trim(s)) for s in lines)>825: size-=1
        for j,s in enumerate(lines):
            t=trim(s)
            # A narrow dark stroke makes the opening readable over moving highlights.
            self.d.text((79,1200+j*(size+22)),t,font=font(size),anchor='lt',stroke_width=3,stroke_fill=(14,20,20,165),fill=WHITE)
            self.rich(79,1200+j*(size+22),t,size)

    def caption(self,cue):
        lines=display_captions(cue['lines'])
        size=62
        while max(font(size).getlength(s) for s in lines)>808: size-=1
        if size<48 or len(lines)>2: raise ValueError('Subtitle needs a different break: '+str(lines))
        lens=[font(size).getlength(s) for s in lines]
        width=max(lens)+70
        x=508; row=size+15
        top=1500 if len(lines)==1 else 1422
        bottom=top+(len(lines)-1)*row+size+39
        self.d.rounded_rectangle((int(x-width/2),top,int(x+width/2),bottom),radius=18,fill=(16,22,22,197))
        for j,(s,w) in enumerate(zip(lines,lens)):
            self.rich(x-w/2,top+17+j*row,s,size)

    def powder(self,i):
        if i in (4,5):
            self.card((76,197,757,385))
            self.text(108,224,'试甜味',34,self.accent)
            self.text(108,290,'入口',58,WHITE if i==4 else MUTED)
            self.line((268,319,331,319),(195,202,198,210),3)
            self.text(361,290,'喝完以后',58,WHITE if i==5 else MUTED)
            x=107 if i==4 else 360; self.line((x,365,x+(113 if i==4 else 217),365),width=5)
        if 8<=i<=10:
            self.card((76,182,910,516))
            self.text(109,209,'同样一条粉',38,self.accent)
            self.line((109,275,872,275),(255,255,255,50),2)
            def cup(x,y,w,h,col):
                poly=[(x,y),(x+10,y+h),(x+w-10,y+h),(x+w,y)]
                liquid=[(x+5,y+h*.39),(x+10,y+h-3),(x+w-10,y+h-3),(x+w-4,y+h*.39)]
                self.d.polygon(liquid,fill=col);self.line(poly,(242,246,238,255),4)
                self.line((x-2,y,x+w+2,y),(242,246,238,255),4)
            cup(125,335,76,65,'#D6A562'); self.text(234,345,'小杯',47)
            self.line((458,312,458,467),(255,255,255,60),2)
            cup(498,303,96,99,'#BCB58C'); self.text(611,340,'办公室大杯',43)
            self.text(124,435,'水量少',34,WHITE if i==8 else MUTED,False)
            self.text(500,435,'水量多',34,WHITE if i>=9 else MUTED,False)

    def origin(self,i):
        if i in (3,4):
            self.card((78,205,727,390))
            self.text(110,232,'快递面单',35,self.accent)
            self.text(110,298,'发货地址',43,MUTED,False)
            self.text(348,294,'香港仓库',53)
        if 6<=i<=10:
            mode=0 if i==6 else 1 if i in (7,8) else 2
            self.card((78,196,855,410))
            for j,t in enumerate(('发货','生产','产地')):
                x=111+150*j; self.text(x,225,t,37,self.accent if mode==j else MUTED,mode==j)
                if mode==j:self.line((x,280,x+77,280),width=5)
            self.text(109,317,('看快递面单','核对厂名、生产地址','核对本批产地文件')[mode],51)
        if i in (12,13):
            self.card((78,194,849,432))
            self.text(111,226,'香港产地来源证',55)
            self.text(111,313,'核对货物描述',40,self.accent)
            self.text(111,378,'证书用途据香港工业贸易署',29,MUTED,False)

    def bottle(self,x,y,k=1):
        x0,y0=x,y;w=int(44*k);h=int(85*k)
        self.d.rounded_rectangle((x0+9,y0,x0+w-9,y0+13),radius=3,outline=self.accent,width=3)
        self.d.rounded_rectangle((x0,y0+15,x0+w,y0+h),radius=9,outline=self.accent,width=3)
        self.line((x0+4,y0+42,x0+w-4,y0+42),width=2)
    def carton(self,x,y):
        c=self.accent
        self.line([(x,y+15),(x+43,y),(x+82,y+16),(x+39,y+32),(x,y+15),(x,y+70),(x+39,y+87),(x+82,y+69),(x+82,y+16)],c,4)
        self.line((x+39,y+32,x+39,y+87),c,3)
    def budget(self,i):
        if i in (2,3) or i in (11,12):
            self.card((77,193,875,400))
            self.text(109,223,'分开核起订量',35,self.accent)
            self.bottle(115,289,.87);self.text(178,304,'成品瓶数',45,WHITE if i in (2,11) else MUTED)
            self.line((447,287,447,369),(255,255,255,55),2)
            self.carton(487,281);self.text(600,304,'彩盒印数',45,WHITE if i in (3,12) else MUTED)
        if 4<=i<=6:
            self.card((77,193,875,413))
            self.text(108,222,'按一瓶配一盒试算',36,self.accent)
            self.text(107,298,'300',71);self.text(250,320,'瓶',41,MUTED)
            if i>=5:
                self.line((377,348,482,348),width=4);self.line([(463,335),(483,348),(463,361)],width=4)
                self.text(545,298,'300',71);self.text(686,320,'个盒',41,MUTED)
        if i==9:
            self.card((77,202,763,358))
            self.text(110,235,'多印的彩盒',53)
            self.text(460,249,'占用首单预算',35,self.accent)

def pages(code):
    f=ROOT/code; out=f/'graphics';out.mkdir(exist_ok=True)
    cues=json.loads((f/'cues.json').read_text('utf8'))
    boxes=[]
    for i,cue in enumerate(cues):
        pg=Page(code)
        if i==0: pg.title(cue)
        else:
            pg.caption(cue)
            {'01':pg.powder,'02':pg.origin,'03':pg.budget}[code](i)
        pg.canvas.save(out/f'g{i:02}.png',compress_level=3)
        boxes.append(pg.boxes)
    (f/'layout-bounds.json').write_text(json.dumps(boxes,ensure_ascii=False),'utf8')

if __name__=='__main__':
    import sys
    for code in (sys.argv[1:] or FILMS):pages(code)
