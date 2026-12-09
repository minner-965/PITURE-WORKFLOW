from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
out=Path(r'C:/Users/Administrator/AppData/Local/Temp/mixcut-five-original-20261130/graphics');out.mkdir(parents=True,exist_ok=True)
F='C:/Windows/Fonts/msyh.ttc'; FB='C:/Windows/Fonts/msyhbd.ttc'
def font(n,b=False):return ImageFont.truetype(FB if b else F,n)
def base(label):
 im=Image.new('RGB',(1080,1920),'#f2eee6');d=ImageDraw.Draw(im);d.rounded_rectangle((60,90,1020,1770),55,fill='#fbfaf7',outline='#ddd6c8',width=3);d.rounded_rectangle((765,150,950,218),30,fill='#eff1e8');d.text((797,165),'画面示意',font=font(30,True),fill='#526b5d');d.text((120,330),label,font=font(46,True),fill='#233b32');return im,d
def save(im,n):im.save(out/(n+'.png'))
def box(d,x,y):
 d.polygon([(x,y),(x+480,y),(x+430,y+270),(x+50,y+270)],fill='#c2a47d',outline='#7b644d',width=6);d.polygon([(x,y),(x+480,y),(x+410,y-150),(x+75,y-150)],fill='#e3d1b4',outline='#7b644d',width=6)
for name,title in [('box_open','盒盖半开时，先看到什么？'),('box_flip','翻盖后，品牌名会被挡住吗？'),('box_page','瓶子和内页，先看到哪一个？'),('box_rotate','先看盒型，再看纸样')]:
 im,d=base(title)
 if name=='box_flip':
  d.polygon([(240,850),(720,850),(650,1150),(290,1150)],fill='#c2a47d',outline='#7b644d',width=6);d.polygon([(240,850),(720,850),(810,650),(360,650)],fill='#dbc6a3',outline='#7b644d',width=6);d.text((365,735),'品牌名',font=font(38,True),fill='#5b4433');d.ellipse((430,690,665,840),fill='#d7a987',outline='#b48263',width=5);d.text((315,1250),'手背遮住正面信息',font=font(34),fill='#526b5d')
 elif name=='box_rotate':
  d.rounded_rectangle((150,650,930,1180),30,fill='#dce8e0',outline='#769489',width=7);d.rounded_rectangle((180,680,900,1110),12,fill='#f7f6ee');box(d,285,890);d.arc((250,730,825,1190),185,335,fill='#517b69',width=12);d.polygon([(775,750),(820,775),(775,800)],fill='#517b69');d.text((335,1230),'盒型预览示意',font=font(34),fill='#526b5d')
 else:
  box(d,300,860);d.rounded_rectangle((475,850,610,1080),25,fill='#f9f5e9',outline='#8da497',width=5);d.rounded_rectangle((490,820,595,860),8,fill='#55776a');d.text((388,748),'内页文字' if name=='box_page' else '品牌名',font=font(38,True),fill='#5b4433');d.text((300,1200),'先看瓶子 / 还是内页？' if name=='box_page' else '瓶子 / 盒盖内页',font=font(33),fill='#526b5d')
 save(im,name)
for name,title in [('cups','两杯，两种用法'),('tea','提起茶包'),('powder','粉末入水后搅散'),('ingredients','原料形态对照')]:
 im,d=base(title)
 if name=='ingredients':
  d.rounded_rectangle((135,650,500,1140),35,fill='#e5e8d3',outline='#aab89e',width=4);d.rounded_rectangle((580,650,945,1140),35,fill='#f4e3c9',outline='#d0b995',width=4)
  for i in range(14):
   x=190+(i%4)*70;y=760+(i//4)*75;d.ellipse((x,y,x+70,y+28),fill='#648e5c')
  d.ellipse((665,815,865,1010),fill='#e4c78e');d.text((200,1190),'切碎植物',font=font(40),fill='#233b32');d.text((685,1190),'粉末',font=font(40),fill='#744f2c')
 else:
  for x in (155,625):
   d.rounded_rectangle((x,760,x+300,1175),45,fill='#f7f4eb',outline='#7e9c93',width=7);d.rectangle((x+12,955,x+288,1130),fill='#d5e7d6' if x==155 else '#e8d4ad');d.arc((x+270,845,x+380,1050),-90,90,fill='#7e9c93',width=12)
  if name=='tea':
   d.line((400,1040,400,790),fill='#397b5d',width=12);d.polygon([(400,755),(375,805),(425,805)],fill='#397b5d')
  if name=='powder':
   d.arc((685,765,885,950),30,305,fill='#a87946',width=12);d.polygon([(860,805),(900,810),(880,850)],fill='#a87946')
  y=790 if name=='tea' else 920;d.line((300,600,300,y),fill='#8a765f',width=6);d.polygon([(260,y),(340,y),(330,y+95),(270,y+95)],fill='#b39b70');d.line((820,665,785,1000),fill='#9a8268',width=14);d.ellipse((758,975,812,1028),fill='#9a8268');d.text((218,1245),'茶包',font=font(38),fill='#385f4a');d.text((686,1245),'冲饮粉',font=font(38),fill='#8d643f')
 save(im,name)
for name,title,status in [('order','订单与仓库，两端看','已生成运单号'),('label','打印面单并贴箱','待揽收'),('pickup','物流状态更新','已揽收'),('timeline','对照两个时间点','下单 → 单号 → 揽收')]:
 im,d=base(title);d.rounded_rectangle((125,600,470,1250),45,fill='#e4ece8',outline='#78988c',width=6);d.rounded_rectangle((150,665,445,1150),12,fill='white');d.text((180,725),'订单进度',font=font(35,True),fill='#29463b');d.text((180,825),status,font=font(31,True),fill='#397b5d');d.line((180,920,415,920),fill='#c6d6ce',width=4);d.rounded_rectangle((570,795,920,1120),10,fill='#cead84',outline='#987753',width=6);d.line((745,795,745,1120),fill='#a5835e',width=5);d.rectangle((650,845,840,925),fill='#f7f4ea');d.text((672,860),'面单示意',font=font(28),fill='#62594f');d.text((175,1330),'左：买家看到的状态',font=font(31),fill='#526b5d');d.text((575,1380),'右：货物实际位置',font=font(31),fill='#7b644d');save(im,name)
print('created',len(list(out.glob('*.png'))))
