"""Create a bounded contact sheet from already-cut media files."""
import io, re, subprocess
from PIL import Image, ImageDraw, ImageFont, ImageOps

def make_contact_sheet(folder, shots, ffmpeg):
    if not shots:
        return None
    cols=min(len(shots),8); rows=(len(shots)+cols-1)//cols
    width,height,label=200,150,26
    canvas=Image.new('RGB',(cols*width,rows*(height+label)),'black'); draw=ImageDraw.Draw(canvas)
    try: font=ImageFont.truetype('arial.ttf',20)
    except OSError: font=ImageFont.load_default()
    for i,shot in enumerate(shots):
        middle=max(0.0,(shot['end']-shot['start'])/2)
        frame=subprocess.run([ffmpeg,'-v','error','-ss',str(middle),'-i',str(folder/shot['file']),'-frames:v','1','-f','image2pipe','-vcodec','mjpeg','-'],capture_output=True,check=True,timeout=60)
        with Image.open(io.BytesIO(frame.stdout)) as image: thumb=ImageOps.contain(image.convert('RGB'),(width,height))
        x,y=(i%cols)*width,(i//cols)*(height+label)
        canvas.paste(thumb,(x+(width-thumb.width)//2,y+(height-thumb.height)//2))
        number=int(re.match(r'shot_(\d+)',shot['file']).group(1))
        draw.text((x+6,y+height+1),f'{number:02d}',fill='yellow',font=font)
    target=folder/'镜头表.jpg'; temp=folder/'镜头表.tmp.jpg'
    canvas.save(temp,quality=90); temp.replace(target)
    return target
