from PIL import Image,ImageDraw,ImageFont
from pathlib import Path
p=Path(r'C:/Users/Administrator/AppData/Local/Temp/mixcut-five-original-20261130/graphics');im=Image.new('RGB',(1080,1920),'#f2eee6');d=ImageDraw.Draw(im);f='C:/Windows/Fonts/msyh.ttc';b='C:/Windows/Fonts/msyhbd.ttc';font=lambda n, bold=False:ImageFont.truetype(b if bold else f,n)
d.rounded_rectangle((60,90,1020,1770),55,fill='#fbfaf7',outline='#ddd6c8',width=3);d.text((105,245),'按项目核对文件',font=font(50,True),fill='#233b32');d.text((105,325),'下列为脱敏样张局部',font=font(30),fill='#526b5d')
for i,(file,crop,label) in enumerate([(r'E:/共享文件夹/素材库/三个证书/产品检查证书.png',(130,150,470,210),'《食物检查证书》'),(r'E:/共享文件夹/素材库/三个证书/原产地证明.png',(305,108,565,170),'香港产地来源证')]):
 y=530+i*410;d.rounded_rectangle((100,y,980,y+330),28,fill='white',outline='#c3d1c6',width=4);d.text((145,y+35),label,font=font(36,True),fill='#25483a');d.text((145,y+260),'样张局部 · 信息已遮盖',font=font(28),fill='#657a6c');src=Image.open(file).convert('RGB').crop(crop);src.thumbnail((720,130));im.paste(src,(160,y+110))
im.save(p/'certificates.png')
