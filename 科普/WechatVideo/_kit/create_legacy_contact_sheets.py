from pathlib import Path
import json, subprocess, io
from PIL import Image, ImageDraw
root=Path('F:/codex'); out=root/'第7步-科普逐篇创作/旧片实帧';out.mkdir(parents=True,exist_ok=True)
files=sorted((root/'矩阵成片/02-公众号科普').glob('*.mp4'))
ff=root/'WechatVideo/work/hyperframes-tools/ffmpeg/bin/ffmpeg.exe';probe=ff.with_name('ffprobe.exe')
for start in range(0,len(files),7):
 page=Image.new('RGB',(1600,7*200+45),'white');draw=ImageDraw.Draw(page);draw.text((8,8),'Opening                  Main                     Information               Transition                  Ending',fill='black')
 for row,p in enumerate(files[start:start+7]):
  data=json.loads(subprocess.check_output([str(probe),'-v','error','-show_entries','format=duration','-of','json',str(p)]));dur=float(data['format']['duration'])
  for col,fraction in enumerate((.03,.30,.50,.70,.96)):
   result=subprocess.run([str(ff),'-v','error','-ss',str(dur*fraction),'-i',str(p),'-frames:v','1','-vf','scale=180:160:force_original_aspect_ratio=decrease','-f','image2pipe','-vcodec','mjpeg','-'],capture_output=True,check=True)
   image=Image.open(io.BytesIO(result.stdout)).convert('RGB');x=col*320+(320-image.width)//2;y=45+row*200;page.paste(image,(x,y));draw.text((col*320+5,y+165),f'{start+row+1:02} {fraction:.0%}',fill='black')
  draw.text((8,45+row*200+180),p.stem[:42],fill='black')
 page.save(out/f'page-{start//7+1:02}.jpg',quality=90)
print('videos',len(files),'pages',(len(files)+6)//7,'output',out)
