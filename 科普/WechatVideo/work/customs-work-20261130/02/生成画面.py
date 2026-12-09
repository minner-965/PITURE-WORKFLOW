from pathlib import Path
from PIL import Image,ImageDraw,ImageFont,ImageOps
p=Path(r'F:\codex\WechatVideo\work\customs-work-20261130\02'); font=r'F:\codex\.agents\skills\wanwuhui-science-video\assets\fonts\NotoSansCJKsc-Bold.otf'
def canvas(bg):
 im=Image.new('RGB',(1080,1920),bg);return im,ImageDraw.Draw(im)
def text(d,xy,s,size,c):d.text(xy,s,font=ImageFont.truetype(font,size),fill=c,stroke_width=0)
im,d=canvas('#f7f1df');text(d,(75,190),'这批片剂',86,'#133c3d');text(d,(75,300),'检出什么？',86,'#133c3d');d.rounded_rectangle((72,560,1008,830),24,fill='#d9e8de');text(d,(112,600),'监测对象',44,'#49625b');text(d,(112,680),'跨境电商零售进口样品',48,'#143c3c');d.rounded_rectangle((72,905,1008,1175),24,fill='#153e40');text(d,(112,945),'检出结果',44,'#d2d3aa');text(d,(112,1025),'非食品原料',68,'#fff2cf');im.save(p/'frame1.png')
im,d=canvas('#f4eee0');text(d,(75,160),'海关通告原句',65,'#173d3b');d.rounded_rectangle((65,350,1015,710),22,fill='white');source=Image.open(p/'官网页面.png').crop((230,704,548,750));source=source.resize((850,123),Image.Resampling.LANCZOS);im.paste(source,(115,470));text(d,(85,800),'具体原料名称',52,'#33504c');text(d,(85,890),'通告未公布',72,'#ae4e35');text(d,(75,1195),'海关总署进出口食品安全局',32,'#53605a');text(d,(75,1250),'2026年11月16日',32,'#53605a');im.save(p/'frame2.png')
im,d=canvas('#f4eee0');text(d,(85,125),'核对涉事产品',65,'#173d3b');d.rounded_rectangle((70,300,1010,1080),28,fill='white');text(d,(120,380),'通告涉事批号',48,'#53605a');text(d,(120,490),'1006250312',86,'#143d3b');d.line((120,650,960,650),fill='#d7dfd7',width=4);text(d,(120,720),'品名和批号吻合',48,'#334d48');text(d,(120,810),'立即停止使用',68,'#ad4c38');text(d,(85,1190),'海关总署进出口食品安全局',32,'#53605a');text(d,(85,1250),'2026年11月16日',32,'#53605a');im.save(p/'frame3.png')
im,d=canvas('#143b3c');src=Image.open(p/'三角形片剂.jpg').convert('RGB').crop((0,325,720,960));src=ImageOps.fit(src,(1080,930),method=Image.Resampling.LANCZOS);im.paste(src,(0,190));text(d,(80,1190),'片剂打样前',66,'#fff2cf');text(d,(80,1285),'先列原料清单',66,'#fff2cf');text(d,(80,1390),'项目流程画面示意',32,'#e8c996');im.save(p/'frame4.png')


im=Image.open(p/'frame4.png');d=ImageDraw.Draw(im);d.rectangle((75,1380,600,1450),fill='#143b3c');text(d,(80,1390),'灌装流程示意',32,'#e8c996');im.save(p/'灌装背景.png')

im,d=canvas('#f7f1df');text(d,(75,140),'这批片剂检出什么？',72,'#143d3b');text(d,(75,1350),'片剂形态示意',36,'#33504c');im.save(p/'开场画面.png')
