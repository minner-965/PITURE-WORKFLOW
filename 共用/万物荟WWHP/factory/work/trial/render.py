import bisect
import json
import math
import os
import re
import subprocess
import sys
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT.parents[1] / "outputs" / "四组试剪"
BIN = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "MixCut" / "bin"
FF = str(BIN / "ffmpeg.exe")
FP = str(BIN / "ffprobe.exe")
FPS = 25
TITLES = {
    "01": ("渠道与供货", "货架和快递盒"),
    "03": ("渠道与供货", "从进仓日期倒推"),
    "05": ("产品打样与生产", "跟着一颗胶囊走"),
    "07": ("首单预算与库存", "首单多花的三千块"),
    "11": ("验厂与研发", "换一个瓶盖试试"),
}
KEYWORDS = {
    "01": ["真实订单", "货架", "快递盒"],
    "03": ["进仓", "最晚到仓日", "倒着排"],
    "05": ["多少粒", "数目", "核准"],
    "07": ["三千块", "总货款", "另付的费用"],
    "11": ["跑几只", "拧得稳", "换规格"],
}

def run(args, cwd, log):
    with (cwd / log).open("wb") as out:
        result = subprocess.run(args, cwd=cwd, stdout=out, stderr=subprocess.STDOUT)
    if result.returncode:
        raise RuntimeError((cwd / log).read_text(encoding="utf-8", errors="replace")[-2500:])

def ff(args, cwd, log):
    run([FF, "-hide_banner", "-loglevel", "warning", "-nostdin", "-y", *args], cwd, log)

def probe(path):
    return json.loads(subprocess.check_output([FP, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)]))

def normalize(s):
    return "".join(c for c in s if c.isalnum())

def find_time(cues, phrase, floor=0):
    text = ""
    times = []
    for cue in cues:
        chars = normalize(cue["text"])
        for idx, char in enumerate(chars):
            text += char
            times.append(cue["start"] + (cue["end"] - cue["start"]) * idx / len(chars))
    at = text.find(normalize(phrase), bisect.bisect_left(times, floor))
    return times[at] if at >= 0 else None

def cut_plan(shots, cues, total_frames):
    # Fill unmarked spans between identified phrases in proportion to usable shot lengths.
    anchor = {0: 0, len(shots): total_frames}
    for i, shot in enumerate(shots[1:], 1):
        if not shot.get("cue"):
            continue
        at = find_time(cues, shot["cue"])
        if at is not None and at * FPS > max(v for k, v in anchor.items() if k < i) + FPS:
            anchor[i] = round(at * FPS)
    bounds = [0] * (len(shots) + 1)
    keys = sorted(anchor)
    for left, right in zip(keys, keys[1:]):
        bounds[left] = anchor[left]
        weights = [min(6.5, s["duration"]) for s in shots[left:right]]
        for j in range(1, right-left):
            bounds[left+j] = anchor[left] + round((anchor[right]-anchor[left]) * sum(weights[:j]) / sum(weights))
    bounds[-1] = total_frames
    # Preserve the direction of each cut while easing out a short source or overlong hold.
    for _ in range(6):
        for i in range(1,len(shots)):
            prev, nxt = shots[i-1], shots[i]
            low = max(bounds[i-1]+32, bounds[i+1]-round(nxt["duration"]*FPS*1.25))
            high = min(bounds[i+1]-32, bounds[i-1]+round(prev["duration"]*FPS*1.25))
            if low <= high:
                bounds[i] = max(low, min(high,bounds[i]))
    return bounds

def ts(t):
    cs = max(0,round(t*100))
    return f"{cs//360000}:{cs//6000%60:02}:{cs//100%60:02}.{cs%100:02}"

def subtitles(folder, code, cues, total):
    category,title = TITLES[code]
    styles = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
ScaledBorderAndShadow: yes
WrapStyle: 2
YCbCr Matrix: TV.709
[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Sub,Microsoft YaHei,67,&H00FFFFFF,&H00FFFFFF,&H00161616,&H80000000,-1,0,0,0,100,100,0,0,1,3.6,1.4,2,65,65,0,1
Style: Type,Microsoft YaHei,64,&H00FFFFFF,&H00FFFFFF,&H00222222,&H70000000,-1,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1
[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
"""
    events = []
    def event(a,b,style,text,layer=1):
        if b>a: events.append(f"Dialogue: {layer},{ts(a)},{ts(b)},{style},,0,0,0,,{text}")
    def box(a,b,x,y,w,h,color,alpha="00"):
        event(a,b,"Type",fr"{{\an7\pos({x},{y})\p1\bord0\shad0\1c&H{color}&\1a&H{alpha}&\fad(85,140)}}m 0 0 l {w} 0 {w} {h} 0 {h}",0)
    def label(a,b,x,y,size,text,color="FFFFFF",bold=1):
        event(a,b,"Type",fr"{{\an7\pos({x},{y})\fs{size}\b{bold}\1c&H{color}&\fad(85,140)}}"+text)
    intro_end = 3.00
    width = max(480, int(len(title)*64+100))
    box(0,intro_end,59,159,width,166,"242322","26")
    box(0,intro_end,59,159,8,166,"83D9FF")
    label(0,intro_end,94,180,38,category,"A5DFFF")
    label(0,intro_end,91,225,68,title)
    if code=="07":
        a = find_time(cues,"五百瓶") or 5
        b = find_time(cues,"一千瓶") or a+5
        c = find_time(cues,"再往下看") or b+8
        for start,end,rows in [(a,b,1),(b,c,2)]:
            if end <= start: continue
            box(start,end,60,162,690,128 if rows==1 else 199,"242322","19")
            box(start,end,60,162,8,128 if rows==1 else 199,"83D9FF")
            label(start,end,94,177,32,"首单货款举例","A5DFFF")
            label(start,end,94,219,46,"500 瓶 × 8 元 ＝ 4,000 元")
            if rows==2: label(start,end,94,284,46,"1,000 瓶 × 7 元 ＝ 7,000 元","BFE9FF")
    for q in cues:
        caption = q["text"].strip().replace("\n","")
        caption = caption.rstrip("，。；、")
        if not caption: continue
        if len(caption)>15:
            mid=len(caption)/2
            splits=[k+1 for k,c in enumerate(caption[:-1]) if c in "，？。！、；" and abs(k+1-mid)<=4]
            cut=min(splits,key=lambda x:abs(x-mid)) if splits else round(mid)
            caption=caption[:cut].rstrip("，")+r"\N"+caption[cut:]
        for word in KEYWORDS[code]:
            if word in caption:
                caption=caption.replace(word,r"{\1c&HA5DFFF&}"+word+r"{\1c&HFFFFFF&}",1)
                break
        event(q["start"],min(q["end"],total),"Sub",r"{\an2\pos(540,1530)}"+caption)
    (folder/"edit.ass").write_text(styles+"\n".join(events)+"\n",encoding="utf-8-sig")

def render(code):
    folder = ROOT / code
    cuts = json.loads((ROOT/"shots.json").read_text(encoding="utf-8-sig"))[code]
    cues = json.loads((folder/"captions.json").read_text(encoding="utf-8-sig"))
    voice = folder/"voice.wav"
    dur = float(probe(voice)["format"]["duration"])
    frames=math.ceil(dur*FPS)
    bounds=cut_plan(cuts,cues,frames)
    print("PLAN",code,[(shot.get("label"),round((bounds[i+1]-bounds[i])/FPS,2)) for i,shot in enumerate(cuts)],flush=True)
    subtitles(folder,code,cues,frames/FPS)
    clips=[]
    for i,shot in enumerate(cuts):
        n=bounds[i+1]-bounds[i]
        if n<=0: raise ValueError("Invalid shot duration")
        src=Path(shot["path"])
        start=shot["start"]
        meta=probe(src)
        stream=next(s for s in meta["streams"] if s["codec_type"]=="video")
        avail=min(shot["duration"],float(meta["format"]["duration"])-start-.07)
        if avail<=0: raise ValueError(f"No usable footage in {src}")
        slow=max(1,n/FPS/avail)
        center=max(0,min(1,shot.get("cx",.5)))
        crop=f"crop=w='min(iw,ih*9/16)':h='min(ih,iw*16/9)':x='max(0,min(iw-ow,iw*{center}-ow/2))':y='(ih-oh)/2'"
        tone=""
        if stream.get("color_transfer") in {"arib-std-b67","smpte2084"}:
            tone="zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=mobius:desat=1.5,zscale=t=bt709:m=bt709:r=limited,format=yuv420p,"
        vf=f"{crop},setpts={slow:.7f}*(PTS-STARTPTS),fps={FPS},{tone}scale=1080:1920:flags=bicubic,setsar=1,format=yuv420p,tpad=stop_mode=clone:stop_duration=0.2"
        name=f"cut{i:02}.mp4"
        ff(["-ss",str(start),"-t",f"{min(avail+.06,n/FPS+.25):.4f}","-i",str(src),"-map","0:v:0","-an","-vf",vf,"-frames:v",str(n),"-c:v","libx264","-threads","3","-preset","ultrafast","-crf","16","-map_metadata","-1",name],folder,f"cut{i:02}.log")
        encoded=next(s for s in probe(folder/name)["streams"] if s["codec_type"]=="video")
        if int(encoded["nb_frames"])!=n: raise ValueError(f"{name}, expected {n} frames, found "+encoded["nb_frames"])
        clips.append(name)
    (folder/"cuts.txt").write_text("".join("file '"+c+"'\n" for c in clips),encoding="ascii")
    run(["powershell.exe","-NoProfile","-ExecutionPolicy","Bypass","-File",str(Path(__file__).resolve().parent/"native/concat.ps1"),
         "-List",str(folder/"cuts.txt"),"-Output",str(folder/"picture.mp4")], folder, "mixcut.log")
    OUTPUT.mkdir(parents=True,exist_ok=True)
    dest=OUTPUT/(code+"-"+TITLES[code][1]+".mp4")
    ff(["-i","picture.mp4","-i",str(voice),"-map","0:v","-map","1:a","-vf","ass=edit.ass","-c:v","libx264","-threads","3","-preset","veryfast","-crf","19","-pix_fmt","yuv420p","-color_primaries","bt709","-color_trc","bt709","-colorspace","bt709","-c:a","aac","-b:a","160k","-ar","48000","-ac","2","-movflags","+faststart",str(dest)],folder,"encode.log")
    print("OUTPUT",dest,flush=True)

if __name__=="__main__":
    for code in sys.argv[1:]:
        render(code)
