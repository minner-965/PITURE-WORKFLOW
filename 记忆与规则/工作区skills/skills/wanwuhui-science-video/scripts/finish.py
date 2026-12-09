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
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[4]/"矩阵制片/content"))
from caption_display import display_captions

from common import binary, digest, duration, lines, load_plan, probe, read, run, write


def ass_time(t):
    n=round(t*100);s,c=divmod(n,100);m,s=divmod(s,60);h,m=divmod(m,60)
    return f"{h}:{m:02d}:{s:02d}.{c:02d}"


def caption(line):
    kit=Path(__file__).resolve().parents[4]/"WechatVideo/_kit"
    if str(kit) not in sys.path:sys.path.insert(0,str(kit))
    from science_captions import wrap
    line=line.replace("\\","＼").replace("{","｛").replace("}","｝")
    parts=wrap(line)
    if len(parts)>2: raise ValueError("字幕超过两行，请按干声逐字时间拆屏："+line)
    return r"\N".join(display_captions(parts))


def write_ass(path,timing):
    font=os.environ.get("WW_FONT","Noto Sans CJK SC")
    rules = Path(__file__).resolve().parents[4] / 'WechatVideo/work/account-series/2025-2026/制作规则.json'
    size = int(read(rules)['科普创作']['字幕字号'])
    if re.search(r"[\r\n,]",font):raise ValueError("字幕字体名称无效")
    head=("[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 0\n"
          "[V4+ Styles]\nFormat: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,"
          "Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding\n"
          f"Style: Spoken,{font},{size},&H00FFFFFF,&H00FFFFFF,&H00231610,&H99231610,-1,0,0,0,100,100,0,0,1,5,1,2,110,110,220,1\n"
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


def encode_final(ff, common_in, common_out, out, temp, total, requested_nvenc):
    cpu=["-c:v","libx264","-preset","veryfast","-threads","2","-crf","18"]
    nvenc=["-c:v","h264_nvenc","-preset","p5","-tune","hq","-rc","vbr","-cq","19","-b:v","0"]
    encoder="libx264";fallback_reason=None
    for chosen,encoding in ([("h264_nvenc",nvenc),("libx264",cpu)] if requested_nvenc else [("libx264",cpu)]):
        try:
            run([*common_in,*encoding,*common_out],cwd=temp)
            run([ff,"-v","error","-xerror","-i",out,"-f","null","-"])
            info=probe(out);tracks=info["streams"];end=float(info["format"]["duration"])
            if ([(s["codec_type"],s["codec_name"]) for s in tracks]!=[("video","h264"),("audio","aac")]
                or tracks[0].get("pix_fmt")!="yuv420p" or [tracks[0].get("width"),tracks[0].get("height")]!=[1080,1920]
                or tracks[0].get("avg_frame_rate")!="30/1" or tracks[1].get("channels")!=2 or abs(total-end)>.09):
                raise ValueError("输出文件的编码、像素格式、尺寸、帧率、声道或时长不匹配")
            encoder=chosen;break
        except (subprocess.SubprocessError,OSError,ValueError,KeyError,IndexError) as exc:
            out.unlink(missing_ok=True)
            if chosen!="h264_nvenc":raise
            fallback_reason=str(exc)[:300]
            print("NVENC 不可用或验收失败，清理临时文件后改用 libx264",flush=True)
    return encoder,fallback_reason,info,tracks,end


def finish(ep):
    p=load_plan(ep, production=True);t=read(ep/"timing.json");ff=binary("ffmpeg")
    sys.path.insert(0,str(Path(__file__).resolve().parents[4]/"WechatVideo/work/account-series/2025-2026"))
    from voice_profile import signature, voice_directory, selected_voice
    manifest=read(voice_directory(ep)/"voice-manifest.json")
    if manifest.get('provider')!='cosyvoice-cli' or manifest.get('voice')!=selected_voice(ep) or manifest.get('signature')!=signature(ep=ep):
        raise ValueError('单篇人声版本已过期，请重新录制')
    for i,take in enumerate(manifest.get('takes',[]),1):
        if digest(ep/'takes'/f'{i:02}.wav')!=take.get('audioSHA256'):
            raise ValueError('单篇录音与音色台账不符')
    if t["planSHA256"]!=digest(ep/"plan.json") or t["narrationSHA256"]!=digest(ep/"narration.wav"):
        raise ValueError("旁白或脚本有变，请重做音频时间轴并渲染匹配的画面")
    kit=Path(__file__).resolve().parents[4]/"WechatVideo/_kit"
    if str(kit) not in sys.path:sys.path.insert(0,str(kit))
    from science_captions import prepare as prepare_captions
    revised=prepare_captions(ep,p,t)
    if revised["cues"]!=t["cues"]:
        write(ep/"干声字幕对齐.json",dict(narrationSHA256=t["narrationSHA256"],cues=revised["cues"]))
        write(ep/"timing.json",revised)
        t=revised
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
        sys.path.insert(0,str(Path(__file__).resolve().parents[4]/"WechatVideo/work/account-series/chronicle"))
        from production import mix_voice_forward
        (ep/'film/assets').mkdir(parents=True,exist_ok=True)
        result=mix_voice_forward(ep,ff,ep/'narration.wav',music,total)
        evidence=result['mixEvidence'];stage=ep/'audio-master'
        shutil.copyfile(stage/'voice-master.wav',v);shutil.copyfile(stage/'music-master.wav',b);shutil.copyfile(stage/'mix.wav',mix)
        write_ass(temp/"captions.ass",t)
        fontdir=temp/"fonts";fontdir.mkdir()
        shutil.copyfile(Path(__file__).resolve().parents[1]/"assets/fonts/NotoSansCJKsc-Bold.otf",fontdir/"NotoSansCJKsc-Bold.otf")
        logo=Path(__file__).resolve().parents[4]/"万物荟/WWHP/media/素材库/公司商标/萬物薈-香港製造-组合商标-透明.png"
        if not logo.is_file(): raise ValueError("权威品牌标识不存在")
        common_in=[*args,"-i",picture,"-i",mix,"-loop","1","-framerate","30","-i",logo,"-filter_complex",
                   "[2:v]scale=220:-1[logo];[0:v][logo]overlay=50:55:shortest=1,ass=captions.ass:fontsdir=fonts[v]",
                   "-map","[v]","-map","1:a:0"]
        common_out=["-pix_fmt","yuv420p","-color_range","tv","-colorspace","bt709","-color_primaries","bt709","-color_trc","bt709","-c:a","aac","-b:a","192k","-movflags","+faststart","-t",dur,out]
        requested_nvenc=os.environ.get("WW_VIDEO_NVENC")=="1"
        encoder,fallback_reason,info,tracks,end=encode_final(ff,common_in,common_out,out,temp,total,requested_nvenc)
        check=verify_mix(out,v,b)
        from film_qc_worker import mix as measure_mix
        from film_qc import mix_evidence_valid,mix_gap_valid
        actual=temp/'actual.wav';reference=temp/'reference.wav';narration=temp/'narration.wav'
        run([*args,"-i",out,"-ar","48000","-ac","2","-c:a","pcm_s16le",actual])
        run([*args,"-i",music,"-t","10","-ar","48000","-ac","2","-c:a","pcm_s16le",reference])
        run([*args,"-i",ep/'narration.wav',"-ar","48000","-ac","1","-c:a","pcm_s16le",narration])
        measured=measure_mix(dict(voice=str(v),music=str(b),mix=str(mix),actual=str(actual),narration=str(narration),music_reference=str(reference)))
        rules=read(Path(__file__).resolve().parents[4]/'WHFactory/project/work/wanwuhui_1125/制作规则.json')['music']
        if not mix_evidence_valid(measured) or not mix_gap_valid(measured['speaking_gap_db'],rules['speaking_margin_target_db'],rules['speaking_margin_tolerance_db']):
            raise ValueError('实际成片混音未通过独立分轨核验')
        check['evidence']=evidence;check['measured']=measured
        from audio import make_srt
        srt=make_srt(t["cues"],caption)
        (temp/"成片.srt").write_text(srt,"utf-8-sig");(temp/"口播稿.md").write_text(make_script(p,t),"utf8")
        shutil.copyfile(temp/'成片.srt', temp/'captions.srt')
        chart=read(ep/"picture-plan.json")
        if chart.get("planSHA256")!=t["planSHA256"] or chart.get("visualProjectSHA256")!=digest(ep/"visual-project.json"):
            raise ValueError("画面工程仍对应旧稿或旧版逐镜工程")
        write(temp/"验收.json",dict(title=p["title"],duration=end,dimensions=[1080,1920],fps=30,usedAssets=chart.get("assets",[]),
              opener=t["opener"],voice=manifest["voice"],voiceSignature=manifest["signature"],voiceIdentity=manifest["identity"],tempo=t["tempo"],mix=check,
              videoEncoder=encoder,videoEncoderRequested="h264_nvenc" if requested_nvenc else "libx264",videoEncoderFallback=fallback_reason,
              filmSHA256=digest(out),planSHA256=t["planSHA256"],srtSHA256=digest(temp/"成片.srt"),scriptSHA256=digest(temp/"口播稿.md")))
        os.replace(out,ep/"成片.mp4")
        for name in ("成片.srt","captions.srt","口播稿.md","验收.json"):os.replace(temp/name,ep/name)
    print(ep/"成片.mp4")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("episode",type=Path)
    finish(parser.parse_args().episode.resolve())
