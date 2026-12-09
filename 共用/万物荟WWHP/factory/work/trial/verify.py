import io
import json
import math
import subprocess
import sys
from PIL import Image, ImageDraw
from render import ROOT, OUTPUT, TITLES, FF, probe

for code in sys.argv[1:]:
    path=OUTPUT/(code+"-"+TITLES[code][1]+".mp4")
    meta=probe(path)
    v=next(s for s in meta["streams"] if s["codec_type"]=="video")
    a=next(s for s in meta["streams"] if s["codec_type"]=="audio")
    expected={"01":41,"05":43,"07":47,"11":44}[code]
    assert v["width"]==1080 and v["height"]==1920 and v["codec_name"]=="h264" and a["codec_name"]=="aac"
    assert abs(float(v["duration"])-expected)<.12 and abs(float(a["duration"])-expected)<.12, (v["duration"],a["duration"])
    cues=json.loads((ROOT/code/"captions.json").read_text(encoding="utf8"))
    pictures=Image.new("RGB",(230*5,432*2),(30,30,30))
    draw=ImageDraw.Draw(pictures)
    indices=[0,1,2,3,4,len(cues)//2,len(cues)//2+1,len(cues)-4,len(cues)-2,len(cues)-1]
    for j,i in enumerate(indices):
        t=(cues[i]["start"]+cues[i]["end"])/2
        frame=subprocess.check_output([FF,"-v","error","-ss",str(t),"-i",str(path),"-frames:v","1","-vf","scale=225:400","-c:v","mjpeg","-f","image2pipe","-"])
        im=Image.open(io.BytesIO(frame)).convert("RGB")
        x,y=(j%5)*230,(j//5)*432
        pictures.paste(im,(x,y)); draw.text((x+4,y+404),f"{t:.1f}s",fill="white")
    pictures.save(ROOT/code/"review.jpg",quality=88)
    cmd=[FF,"-v","error","-i",str(path),"-map","0:v","-map","0:a","-f","null","-"]
    subprocess.run(cmd,check=True)
    print(code, v["nb_frames"],v["duration"],a["duration"],path.stat().st_size,flush=True)
