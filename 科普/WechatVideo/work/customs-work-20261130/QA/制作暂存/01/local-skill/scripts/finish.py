"""Mix verified stems, burn timed captions and check the actual delivery."""
import argparse
from array import array
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from common import binary, digest, duration, lines, load_plan, probe, read, run, write


def ass_time(t):
    n=round(t*100);s,c=divmod(n,100);m,s=divmod(s,60);h,m=divmod(m,60)
    return f"{h}:{m:02d}:{s:02d}.{c:02d}"


def caption(line):
    line=line.replace("\\","＼").replace("{","｛").replace("}","｝")
    if len(line)<=17:return line
    mid=len(line)/2
    candidates=[m.end() for m in re.finditer(r"[，。；！？、]",line) if 4<=m.end()<=len(line)-4]
    cut=min(candidates,key=lambda x:abs(x-mid)) if candidates else round(mid)
    return line[:cut]+r"\N"+line[cut:]


def write_ass(path,timing):
    font=os.environ.get("WW_FONT","Noto Sans CJK SC")
    if re.search(r"[\r\n,]",font):raise ValueError("字幕字体名称无效")
    head=("[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 0\n"
          "[V4+ Styles]\nFormat: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,"
          "Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding\n"
          f"Style: Spoken,{font},55,&H00FFFFFF,&H00FFFFFF,&H00231610,&H99231610,-1,0,0,0,100,100,0,0,1,4,1,2,110,110,220,1\n"
          "[Events]\nFormat: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text\n")
    body="".join(f"Dialogue: 0,{ass_time(c['start'])},{ass_time(c['end'])},Spoken,,0,0,0,,{caption(c['text'])}\n" for c in timing["cues"])
    path.write_text(head+body,"utf-8-sig")


def mono(path):
    x=array("f");x.frombytes(subprocess.check_output([binary("ffmpeg"),"-v","error","-i",str(path),"-vn","-ac","1","-ar","8000","-f","f32le","-"]))
    if __import__("sys").byteorder!="little":x.byteswap()
    return x


def verify_mix(film,voice,bed):
    y,v,b=(mono(p) for p in (film,voice,bed));n=min(map(len,(y,v,b)))
    if n<8000:raise ValueError("音轨太短")
    dot=lambda a,c:sum(x*z for x,z in zip(a[:n],c[:n]))/n
    vv,bb,vb=dot(v,v),dot(b,b),dot(v,b);yv,yb,yy=dot(y,v),dot(y,b),dot(y,y)
    det=vv*bb-vb*vb
    if det<1e-12 or bb<=1e-6:raise ValueError("两条独立的有效音轨未就绪")
    voice_gain=(yv*bb-yb*vb)/det;bed_gain=(yb*vv-yv*vb)/det
    fit=(voice_gain*yv+bed_gain*yb)/max(yy,1e-12)
    if not (.45 < voice_gain < 1.55 and .45 < bed_gain < 1.55 and fit>.94):
        raise ValueError(f"成片未匹配人声/配乐，{voice_gain:.3f}、{bed_gain:.3f}、{fit:.3f}")
    return dict(voiceGain=round(voice_gain,3),musicGain=round(bed_gain,3),explainedEnergy=round(fit,5))


def make_script(p,t):
    sections=["# "+p["title"]]
    for field, label in (("summary", "原文要点"), ("hookNote", "钩子判断")):
        if p.get(field):
            sections.extend(["## "+label, p[field]])
    sections.extend([f"## 可直接拍的口播稿｜{t['duration']:.1f} 秒",
                     *["".join(s["lines"]) for s in p["scenes"]],"## 来源",p["source"]])
    for s in p.get("references",[]):sections.append(s)
    return "\n\n".join(sections)+"\n"


def finish(ep):
    p=load_plan(ep, production=True);t=read(ep/"timing.json");ff=binary("ffmpeg")
    if t["planSHA256"]!=digest(ep/"plan.json") or t["narrationSHA256"]!=digest(ep/"narration.wav"):
        raise ValueError("旁白或脚本有变，请重做音频时间轴并渲染匹配的画面")
    if t["tempo"]!=1.0 or t["opener"]>3.01 or "".join(c["text"] for c in t["cues"])!="".join(lines(p)):
        raise ValueError("配音速度、开场或字幕与文案不符")
    if "".join(lines(p)).find("图片为生成示意图")>=0:raise ValueError("口播含制作说明")
    total=t["duration"];picture=ep/"picture.mp4";probeinfo=probe(picture)
    stream=next(s for s in probeinfo["streams"] if s["codec_type"]=="video")
    if [stream["width"],stream["height"]]!=[1080,1920] or stream["avg_frame_rate"]!="30/1" or abs(float(probeinfo["format"]["duration"])-total)>.09:
        raise ValueError("净画面尺寸、帧率或时长与 9:16 时间轴不符")
    if not math.isfinite(total) or total<=0 or abs(duration(ep/"narration.wav")-total)>.09:
        raise ValueError("导出时间轴与实际口播录音不符")
    music=ep/"music.wav"
    if not music.is_file():raise ValueError("缺少独立配乐。可运行 audio.py music。")
    with tempfile.TemporaryDirectory(prefix=".export-",dir=ep) as tmp:
        temp=Path(tmp);v=temp/"voice.wav";b=temp/"bed.wav";mix=temp/"mix.wav";out=temp/"final.mp4"
        args=[ff,"-v","error","-y"];dur=f"{total:.6f}"
        run([*args,"-i",ep/"narration.wav","-af","loudnorm=I=-17:TP=-2.5:LRA=8,aresample=48000",
             "-t",dur,"-ac","2","-c:a","pcm_s16le",v])
        graph=("[0:a]loudnorm=I=-29:TP=-8:LRA=8,aresample=48000,aformat=channel_layouts=stereo[bed];"
               "[bed][1:a]sidechaincompress=threshold=0.065:ratio=1.8:attack=45:release=320,"
               f"afade=t=out:st={max(0,total-.55):.4f}:d=0.55")
        run([*args,"-stream_loop","-1","-t",dur,"-i",music,"-i",v,"-filter_complex",graph,"-t",dur,"-c:a","pcm_s16le",b])
        run([*args,"-i",v,"-i",b,"-filter_complex","[0:a][1:a]amix=inputs=2:normalize=0:duration=longest,alimiter=limit=0.94:level=0:latency=1",
             "-t",dur,"-ar","48000","-ac","2","-c:a","pcm_s16le",mix])
        write_ass(temp/"captions.ass",t)
        fontdir=temp/"fonts";fontdir.mkdir()
        shutil.copyfile(Path(__file__).resolve().parents[1]/"assets/fonts/NotoSansCJKsc-Bold.otf",fontdir/"NotoSansCJKsc-Bold.otf")
        run([*args,"-i",picture,"-i",mix,"-map","0:v:0","-map","1:a:0","-vf","ass=captions.ass:fontsdir=fonts",
             "-c:v","libx264","-preset","veryfast","-threads","2","-crf","18","-pix_fmt","yuv420p","-c:a","aac",
             "-b:a","192k","-movflags","+faststart","-t",dur,out],cwd=temp)
        run([ff,"-v","error","-xerror","-i",out,"-f","null","-"])
        info=probe(out);tracks=info["streams"];end=float(info["format"]["duration"])
        if [(s["codec_type"],s["codec_name"]) for s in tracks]!=[("video","h264"),("audio","aac")] or tracks[1]["channels"]!=2 or abs(total-end)>.09:
            raise ValueError("输出文件的编码、声道或时长不匹配")
        check=verify_mix(out,v,b)
        from audio import make_srt
        srt=make_srt(t["cues"])
        (temp/"成片.srt").write_text(srt,"utf-8-sig");(temp/"口播稿.md").write_text(make_script(p,t),"utf8")
        chart=read(ep/"picture-plan.json") if (ep/"picture-plan.json").exists() else {}
        if chart and chart.get("planSHA256")!=t["planSHA256"]:raise ValueError("画面工程仍对应旧稿")
        write(temp/"验收.json",dict(title=p["title"],duration=end,dimensions=[1080,1920],fps=30,usedAssets=chart.get("assets",[]),
              opener=t["opener"],voice=p.get("voice","杨平"),tempo=t["tempo"],mix=check,
              filmSHA256=digest(out),planSHA256=t["planSHA256"],srtSHA256=digest(temp/"成片.srt"),scriptSHA256=digest(temp/"口播稿.md")))
        os.replace(out,ep/"成片.mp4")
        for name in ("成片.srt","口播稿.md","验收.json"):os.replace(temp/name,ep/name)
    print(ep/"成片.mp4")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("episode",type=Path)
    finish(parser.parse_args().episode.resolve())
