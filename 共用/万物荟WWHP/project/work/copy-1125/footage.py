from pathlib import Path
from io import BytesIO
import subprocess
import os
import json
from PIL import Image, ImageDraw, ImageFont, ImageOps

base = Path("E:/素材共享/素材库")
work = Path(__file__).resolve().parent
binary = Path(os.environ["LOCALAPPDATA"]) / "Programs/MixCut/bin"
vertical = "万物荟素材库/工厂竖屏素材/26.10.30/"
brown = "万物荟素材库/工厂竖屏素材/26.11.2/"
records = [
    "开头/药罐产品短视频制作需求.mp4","开头/药罐产品短视频制作需求 (3).mp4",
    "开头/药罐产品短视频制作需求 (6).mp4","开头/药罐产品短视频制作需求 (10).mp4",
    "海运港口（剪辑/1.mp4","海运港口（剪辑/4.mp4","海运港口（剪辑/8.mp4",
    "合作画面（剪辑/1.mp4","合作画面（剪辑/5.mp4","合作画面（剪辑/9.mp4",
    "万物荟素材库/北京展会10.21/2026-10-20 154804.mp4","万物荟素材库/北京展会10.21/2026-10-21 092030.mp4",
    "剂型（剪辑/盖子展示.mp4","剂型（剪辑/胶囊.mp4","剂型（剪辑/通用片剂3.mp4",
    "剂型展示.mp4",vertical+"操作机器2.mp4",vertical+"分料.mov",
    vertical+"混料.mp4",vertical+"白色瓶子流水线展示.mp4",vertical+"灌装粒子2.mov",
    vertical+"硬胶囊制作2.mp4",vertical+"清洁机器.mp4",vertical+"磨砂玻璃瓶成品2.mp4",
    vertical+"添加原材料.mp4",brown+"祛湿黑瓶理瓶生产线（竖屏）.mp4",
    brown+"祛湿黑瓶贴瓶标（竖屏）.mp4",brown+"祛湿黑瓶旋盖（竖屏）.mp4",
    "万物荟素材库/北京展会10.21/成品未剪辑/2026-10-21 112520.mov",
    "万物荟素材库/北京展会10.21/成品未剪辑/2026-10-21 131554.mov"
]
font=ImageFont.truetype("C:/Windows/Fonts/msyh.ttc",16)
info=[]
for i,rel in enumerate(records):
    p=base / rel
    if not p.is_file():
        print("MISSING", rel)
        continue
    raw=subprocess.check_output([str(binary/"ffprobe.exe"),"-v","error","-show_entries","format=duration:stream=codec_type,width,height","-of","json",str(p)])
    data=json.loads(raw)
    duration=float(data["format"]["duration"])
    video=next(s for s in data["streams"] if s["codec_type"]=="video")
    # Sample close to the start and once more within the same editable excerpt.
    t1=min(0.55,duration*.15)
    t2=min(3.3,duration*.65)
    imgs=[]
    for sec in [t1,t2]:
        frame=subprocess.check_output([str(binary/"ffmpeg.exe"),"-nostdin","-v","error","-threads","1","-ss",f"{sec:.3f}","-i",str(p),"-frames:v","1","-vf","scale=180:210:force_original_aspect_ratio=decrease","-threads","1","-c:v","mjpeg","-f","image2pipe","pipe:1"])
        imgs.append(Image.open(BytesIO(frame)).convert("RGB"))
    if i%9==0:
        sheet=Image.new("RGB",(1008,742),"#24262b")
        draw=ImageDraw.Draw(sheet)
    col=(i%9)%3
    row=(i%9)//3
    x=col*336
    y=row*247
    for j,img in enumerate(imgs):
        img.thumbnail((165,202))
        sheet.paste(img,(x+int(j*167+(165-img.width)/2),y+(202-img.height)//2))
    disp=p.stem if len(p.stem)<17 else p.stem[:16]
    draw.text((x+2,y+205),f"M{i+1:02} {disp}  {duration:.1f}s",fill="white",font=font)
    if i%9==8 or i==len(records)-1:
        sheet.save(work/f"footage-{i//9+1}.jpg",quality=90)
    info.append(dict(code=f"M{i+1:02}",relative=rel,duration=round(duration,2),w=video["width"],h=video["height"],times=[round(t1,1),round(t2,1)]))
(work/"footage.json").write_text(json.dumps(info,ensure_ascii=False,indent=2),encoding="utf-8")
