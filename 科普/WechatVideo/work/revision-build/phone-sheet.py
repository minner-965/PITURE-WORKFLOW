from pathlib import Path
from PIL import Image,ImageDraw
folder=Path('work/revision-build/snapshots')
indices=[1,3,4,5,6]
images=sorted(folder.glob('frame-*.png'))
out=Image.new('RGB',(1210,465),(38,42,40))
draw=ImageDraw.Draw(out)
for i,k in enumerate(indices):
    im=Image.open(images[k]).convert('RGB').resize((234,416),Image.Resampling.LANCZOS)
    out.paste(im,(6+i*241,6))
    draw.text((7+i*241,431),images[k].stem.split('at-')[-1],fill='white')
out.save('work/revision-build/phone-sheet.jpg',quality=94)

