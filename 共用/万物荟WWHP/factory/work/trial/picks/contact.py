import concurrent.futures, subprocess, os, json, io
from pathlib import Path
from PIL import Image, ImageDraw
p=Path(__file__).parent
ff=Path(os.environ['LOCALAPPDATA'])/'Programs/MixCut/bin/ffmpeg.exe'
base=Path('E:/素材共享/素材库')
bygroup={
'opening':list(Path('C:/Users/Administrator/Documents/Codex/2026-11-24/she/outputs').glob('*.mp4')),
'vertical':list((base/'万物荟素材库/工厂竖屏素材').rglob('*')),
'factory':list((base/'万物荟素材库/10.12工厂视频素材').glob('*')),
'expo':list((base/'万物荟素材库/北京展会10.21').glob('*')),
'business':list((base/'合作画面（剪辑').glob('*')),
'horiz':list((base/'万物荟素材库/横屏剪辑素材').rglob('*')),
'forms':list((base/'剂型（剪辑').glob('*')),
}
def sample(f):
    try:
        b=subprocess.check_output([str(ff),'-loglevel','error','-threads','1','-ss','0.8','-i',str(f),'-frames:v','1','-filter_threads','1','-vf',"scale=152:150:force_original_aspect_ratio=decrease",'-c:v','mjpeg','-threads','1','-f','image2pipe','-'],timeout=22,stderr=subprocess.DEVNULL)
        return Image.open(io.BytesIO(b)).convert('RGB')
    except Exception:return None
db={}
for g,files in bygroup.items():
    files=sorted([f for f in files if f.suffix.lower() in ['.mp4','.mov','.m4v','.avi']]); db[g]=[str(f) for f in files]
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        imgs=list(pool.map(sample,files))
    for st in range(0,len(files),35):
        images=imgs[st:st+35]; canvas=Image.new('RGB',(7*156,((len(images)+6)//7)*174),(30,30,30));d=ImageDraw.Draw(canvas)
        for idx,img in enumerate(images):
            x=(idx%7)*156;y=(idx//7)*174
            if img:canvas.paste(img,(x+(156-img.width)//2,y))
            d.text((x+60,y+150),str(idx+st),fill='white')
        canvas.save(p/f'{g}{st}.jpg',quality=86)
    (p/'index.json').write_text(json.dumps(db,ensure_ascii=False),encoding='utf8')
    print(g,len(files),flush=True)
