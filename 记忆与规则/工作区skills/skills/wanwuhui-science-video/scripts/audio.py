"""Shared factory takes, speech timing and an original stereo score."""
import argparse
from array import array
import math
import os
from pathlib import Path
import random
import re
import shutil
import subprocess
import sys
import tempfile
import wave

from common import binary, digest, lines, load_plan, read, run, write

RATE=24000


def record(ep,plan,force):
    wechat = Path(__file__).resolve().parents[4] / "WechatVideo"
    scope = wechat / "work/account-series/2025-2026"
    script = lines(plan)
    (ep / "source-lines.txt").write_text("\n".join(script) + "\n", encoding="utf-8")
    repairs = ep / "voice-retakes.json"
    if force:
        selected = read(repairs) if repairs.exists() else {}
        for i in set(force):
            if not 1 <= i <= len(script):
                raise ValueError(f"补录编号超出范围：{i}")
            selected[str(i)] = selected.get(str(i), 0) + 1
        write(repairs, selected)
    run([wechat / "_kit/runtime/python/python.exe", "-B", "-X", "utf8",
         scope / "voicestudio_batch.py", ep])
    sys.path.insert(0,str(scope))
    from voice_profile import voice_directory
    dry=voice_directory(ep)
    manifest = read(dry / "voice-manifest.json")
    if [take["text"] for take in manifest["takes"]] != script:
        raise ValueError("录音台账与本篇口播稿不一致。")
    folder = ep / "takes"
    folder.mkdir(exist_ok=True)
    for i, take in enumerate(manifest["takes"], 1):
        source = dry / f"line_{i}.wav"
        if digest(source) != take["audioSHA256"]:
            raise ValueError(f"第 {i} 段录音与验收记录不一致")
        dest = folder / f"{i:02}.wav"
        shutil.copyfile(source, dest)
        write(dest.with_suffix(".json"), dict(text=take["text"], sha256=take["audioSHA256"]))


def silence_bounds(samples):
    step=RATE//100
    powers=[sum(x*x for x in samples[i:i+step])/step for i in range(0,len(samples),step)]
    threshold=max(110**2,max(powers,default=0)*.0008)
    active=[i for i,p in enumerate(powers) if p>=threshold]
    if not active:raise ValueError("录音是静音，请重新导出这一句")
    return active[0]*step,min(len(samples),(active[-1]+1)*step)


def pcm(path,tempo):
    data=subprocess.check_output([binary("ffmpeg"),"-v","error","-i",str(path),"-vn","-af",f"atempo={tempo:.10g}",
                                 "-ac","1","-ar",str(RATE),"-f","s16le","-"])
    samples=array("h");samples.frombytes(data)
    if sys.byteorder!="little":samples.byteswap()
    return samples


def stamp(seconds):
    ms=round(seconds*1000);s,ms=divmod(ms,1000);m,s=divmod(s,60);h,m=divmod(m,60)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def make_srt(cues, caption=None):
    if caption is None:
        from finish import caption
    return "\n\n".join(f"{i}\n{stamp(c['start'])} --> {stamp(c['end'])}\n{caption(c['text']).replace(chr(92)+'N', chr(10))}" for i,c in enumerate(cues,1))+"\n"


def align(ep,plan,path):
    t=read(ep/"timing.json")
    if path.suffix.lower()==".srt":
        def seconds(value):
            h,m,s,ms=map(int,re.split("[:,.]",value))
            return h*3600+m*60+s+ms/1000
        body=path.read_text("utf-8-sig").strip().replace("\r\n","\n")
        cues=[]
        for block in re.split(r"\n[ \t]*\n",body):
            parts=block.splitlines()
            if len(parts)<3 or not parts[0].strip().isdigit():raise ValueError("校对版 SRT 格式错误")
            start,end=parts[1].strip().split(" --> ")
            cues.append(dict(start=seconds(start),end=seconds(end),text="".join(line.strip() for line in parts[2:])))
        a=dict(narrationSHA256=t["narrationSHA256"],cues=cues)
    else:a=read(path)
    if a.get("narrationSHA256")!=digest(ep/"narration.wav") or t["planSHA256"]!=digest(ep/"plan.json"):
        raise ValueError("对齐文件须对应当前实录人声与口播稿")
    cues=a["cues"];prior=0
    for c in cues:
        if not 0<=prior<=c["start"]<c["end"]<=t["duration"]+.001 or not c["text"].strip():
            raise ValueError("字幕时间应随实际口播递增")
        prior=c["end"]
    if "".join(c["text"] for c in cues)!="".join(lines(plan)):
        raise ValueError("字幕与定稿字句不一致，先校正公司名和识别错字")
    t["cues"]=cues;t["aligned"]=True;write(ep/"timing.json",t)
    (ep/"captions.srt").write_text(make_srt(cues),"utf-8-sig")


def prepare(ep,plan,raw_speed):
    takes=ep/"takes"
    with tempfile.TemporaryDirectory(dir=ep) as tmp:
        wd=Path(tmp);cuts=[];scenes=[];cursor=idx=0
        with wave.open(str(wd/"narration.wav"),"wb") as out:
            out.setparams((1,2,RATE,0,"NONE","not compressed"))
            for sc_idx,scene in enumerate(plan["scenes"]):
                scene_start=cursor
                for line_idx,line in enumerate(scene["lines"]):
                    idx+=1;take=takes/f"{idx:02d}.wav"
                    meta=take.with_suffix(".json")
                    if meta.exists() and (read(meta).get("text")!=line or read(meta).get("sha256")!=digest(take)):
                        raise ValueError(f"第 {idx} 段录音与当前文案不一致")
                    x=pcm(take,1.0/raw_speed)
                    first,last=silence_bounds(x)
                    start=max(0,first-round(.055*RATE));end=min(len(x),last+round(.10*RATE))
                    cue_start=(cursor+first-start)/RATE;voice_end=(cursor+last-start)/RATE
                    if idx==1 and voice_end>3.01:raise ValueError(f"完整开场实际 {voice_end:.2f} 秒；缩短钩子并重配。")
                    chunk=x[start:end]
                    if sys.byteorder!="little":chunk.byteswap()
                    out.writeframesraw(chunk.tobytes());cursor+=len(chunk)
                    cuts.append(dict(start=round(cue_start,4),end=round(voice_end+.035,4),text=line,voiceEnd=round(voice_end,4)))
                    gap=round((.19 if line_idx==len(scene["lines"])-1 else .13)*RATE)
                    out.writeframesraw(bytes(2*gap));cursor+=gap
                # Round the end of each scene up to one whole video frame.
                pad=(-cursor)%(RATE//30);out.writeframesraw(bytes(2*pad));cursor+=pad
                scenes.append(dict(start=scene_start/RATE,end=cursor/RATE))
        total=cursor/RATE
        if not cuts or total<=0:raise ValueError("缺少可计时的口播录音")
        for i,c in enumerate(cuts):
            c["end"]=min(c["end"],cuts[i+1]["start"] if i+1<len(cuts) else total)
        old=read(ep/"timing.json") if (ep/"timing.json").is_file() else {}
        keep_alignment=(old.get("aligned") and old.get("narrationSHA256")==digest(wd/"narration.wav") and old.get("planSHA256")==digest(ep/"plan.json"))
        if keep_alignment:cuts=old["cues"]
        srt=make_srt(cuts)
        (wd/"captions.srt").write_text(srt,"utf-8-sig")
        write(wd/"timing.json",dict(duration=total,tempo=1.0,opener=old["opener"] if keep_alignment else cuts[0]["voiceEnd"],aligned=bool(keep_alignment),cues=cuts,scenes=scenes,
                                     planSHA256=digest(ep/"plan.json"),narrationSHA256=digest(wd/"narration.wav")))
        for name in ("narration.wav","captions.srt","timing.json"):os.replace(wd/name,ep/name)
    print(f"{total:.2f} 秒，{idx} 条实际录音字幕")


def score(ep,plan):
    kit=Path(__file__).resolve().parents[4]/"WechatVideo/_kit"
    if str(kit) not in sys.path: sys.path.insert(0,str(kit))
    from science_score import compose
    return compose(ep,plan,read(ep/"timing.json"))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=["record","prepare","align","music"]);p.add_argument("episode",type=Path)
    p.add_argument("--timings",type=Path)
    p.add_argument("--retake",type=int,action="append",default=[]);p.add_argument("--input-speed",type=float,choices=[1.0,1.1],default=1.)
    a=p.parse_args();ep=a.episode.resolve();plan=load_plan(ep, production=True)
    if a.action=="record":record(ep,plan,a.retake)
    elif a.action=="prepare":prepare(ep,plan,a.input_speed)
    elif a.action=="align":
        if not a.timings:p.error("align 需要 --timings 对齐文件")
        align(ep,plan,a.timings)
    else:score(ep,plan)


if __name__=="__main__":main()
