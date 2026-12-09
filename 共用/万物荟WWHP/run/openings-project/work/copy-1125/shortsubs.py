from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
work = Path(__file__).resolve().parent
files = sorted((work / 'frames02').glob('*.jpg'))
rois = []
for p in files:
    with Image.open(p) as im:
        crop = im.crop((26, 618, im.width - 26, 695)).convert('L')
        a = np.asarray(crop)
        nearby_dark = np.asarray(crop.filter(ImageFilter.MinFilter(5))) < 82
        mask = (a > 176) & nearby_dark
    rois.append(mask)
def sim(a,b):
    return (np.count_nonzero(a & b)*2.)/max(1,np.count_nonzero(a)+np.count_nonzero(b))
short = []
for i in range(1, len(files)-1, 2):
    m = rois[i]
    score = max(sim(m,rois[i-1]),sim(m,rois[i+1]))
    if score < .60 and m.sum() > 490:
        short.append((i,score))
width = 480
height = 72
n = len(short)
font = ImageFont.truetype('C:/Windows/Fonts/consola.ttf',16)
out = Image.new('RGB',(width*2,height*((n+1)//2)), '#242429')
d = ImageDraw.Draw(out)
for j, (i,s) in enumerate(short):
    with Image.open(files[i]) as im:
        tile = im.crop((6,615,im.width-6,699)).resize((426,67))
    x = (j//((n+1)//2))*width
    y = (j%((n+1)//2))*height
    out.paste(tile,(x+52,y))
    d.text((x+1,y+22),f'{i*.4:05.1f}',fill='white',font=font)
out.save(work / 'quick02.jpg',quality=90)
print(n)
