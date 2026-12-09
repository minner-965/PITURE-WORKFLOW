"""Build an editable vertical HyperFrames project using six different visual structures."""
import argparse
import hashlib
from html import escape
import json
import math
import os
from pathlib import Path
import shutil

from common import binary, digest, load_plan, probe, read, run, write

SKILL=Path(__file__).resolve().parents[1]
FORMS={"field","document","compare","ledger","route","product"}


def text(value):
    return escape(str(value),quote=True)


def pairlist(data,limit):
    if not isinstance(data,list) or not 1<=len(data)<=limit or any(not isinstance(r,list) or len(r)!=2 for r in data):
        raise ValueError(f"需要 1–{limit} 组确有依据的两列文字")
    return [(text(k),text(v)) for k,v in data]


def source_path(ep,sc):
    path=(ep/sc["media"]).resolve()
    if path.is_file():
        return path
    if not sc.get("libraryPath"):
        raise FileNotFoundError(f"请把本镜素材放到 {path}，或在分镜填写相对共享库的 libraryPath。")
    from series import stable_asset
    root = Path(os.getenv("WW_MEDIA_ROOT",r"E:\素材共享")).resolve()
    rel = sc["libraryPath"]
    stable_asset(rel)
    for folder in ("万物荟工厂","万物荟素材库"):
        variant = rel.replace("万物荟素材库",folder).replace("万物荟工厂",folder)
        candidate = (root/variant).resolve()
        if candidate.is_relative_to(root) and candidate.is_file():
            return candidate
    raise FileNotFoundError(f"此镜未找到素材。单集位置 {path}，共享库位置 {root/rel}。请核对 WW_MEDIA_ROOT 和 libraryPath，或在 media 放入已核实的素材。")


def asset(path,dest,sc):
    start=float(sc.get("mediaStart",0))
    if not math.isfinite(start) or start<0:raise ValueError("mediaStart 无效")
    suffix=path.suffix.lower()
    if suffix in (".jpg",".jpeg",".png",".webp"):
        target=dest/("still-"+digest(path)[:20]+suffix)
        if not target.is_file():shutil.copyfile(path,target)
        return False,"assets/"+target.name
    if suffix not in (".mov",".mp4",".m4v",".mkv",".webm"):raise ValueError("素材需为图片或视频")
    if "stillAt" in sc:
        stamp=float(sc["stillAt"])
        if not math.isfinite(stamp) or stamp<0:raise ValueError("stillAt 无效")
        name=hashlib.sha256(f"{digest(path)}:{stamp}".encode()).hexdigest()[:20]
        target=dest/("still-"+name+".jpg")
        if not target.is_file():
            tmp=target.with_suffix(".new.jpg")
            run([binary("ffmpeg"),"-v","error","-y","-ss",str(stamp),"-i",path,"-frames:v","1","-q:v","2",tmp])
            if not tmp.is_file():raise ValueError("静帧时刻超出实拍范围："+path.name)
            os.replace(tmp,target)
        return False,"assets/"+target.name
    seconds=sc["_length"];meta=probe(path)
    if float(meta["format"]["duration"])+.04 < start+seconds:raise ValueError(f"实拍长度不足，重新选段：{path.name}")
    v=next(st for st in meta["streams"] if st["codec_type"]=="video")
    hdr=v.get("color_transfer") in ("smpte2084","arib-std-b67")
    token=hashlib.sha256(f"{digest(path)}:{start}:{seconds}:sdr-v1".encode()).hexdigest()[:20]
    target=dest/("shot-"+token+".mp4")
    if not target.is_file():
        vf="fps=30,scale=1080:1920:force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1,"
        if hdr:vf+="zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=limited,"
        tmp=target.with_suffix(".new.mp4")
        run([binary("ffmpeg"),"-v","error","-y","-ss",str(start),"-i",path,"-t",str(seconds),"-an","-vf",vf+"format=yuv420p",
             "-c:v","libx264","-threads","2","-preset","veryfast","-crf","18",*(["-color_trc","bt709","-color_primaries","bt709","-colorspace","bt709"] if hdr else []),tmp])
        os.replace(tmp,target)
    return True,"assets/"+target.name


def markup(form,sc,media):
    h=text(sc["headline"]);tag=text(sc.get("tag",""));detail=text(sc.get("detail",""))
    if form=="field":
        return media+f'<div class="field-copy"><p>{tag}</p><h2>{h}</h2></div>'
    if form=="document":
        if not sc.get("evidenceUrl","").startswith("https://") or not sc.get("credit"):raise ValueError("文件镜头需要真实出处 evidenceUrl 和画面署名 credit")
        return f'<figure class="doc-sheet">{media}</figure><div class="doc-margin"><h2>{h}</h2><p>{text(sc["credit"])}</p></div>'
    if form=="compare":
        opts=pairlist(sc.get("sides"),2)
        if len(opts)!=2:raise ValueError("比较镜头需要双方")
        return f'<h2>{h}</h2>'+''.join(f'<div class="lane lane-{c}"><b>{c.upper()}</b><strong>{k}</strong><p>{v}</p></div>' for c,(k,v) in zip("ab",opts))
    if form=="ledger":
        return f'<div class="bill"><h2>{h}</h2>'+''.join(f'<div class="bill-row"><span>{k}</span><b>{v}</b></div>' for k,v in pairlist(sc.get("rows"),5))+f'<p>{detail}</p></div>'
    if form=="route":
        return f'<h2>{h}</h2><ol class="stops">'+''.join(f'<li>{k}<small>{v}</small></li>' for k,v in pairlist(sc.get("stops"),4))+'</ol>'
    return f'<figure>{media}</figure><div class="product-detail"><h2>{h}</h2><p>{detail}</p></div>'


def build(ep,gsap):
    p=load_plan(ep, production=True);tim=read(ep/"timing.json")
    if tim["planSHA256"]!=digest(ep/"plan.json"):raise ValueError("脚本有变，请先重新运行 audio.py prepare")
    if len(tim["scenes"])!=len(p["scenes"]):raise ValueError("画面和录音场次数不符")
    film=ep/"film";dest=film/"assets";dest.mkdir(parents=True,exist_ok=True)
    if not gsap.is_file():raise SystemExit("没有找到 GSAP。安装本地 gsap，或传入 --gsap JS文件路径。")
    shutil.copyfile(gsap,dest/"gsap.min.js")
    shutil.copyfile(SKILL/"assets/fonts/NotoSansCJKsc-Bold.otf",dest/"NotoSansCJKsc-Bold.otf")
    css=(SKILL/"assets/formats.css").read_text("utf8")
    sections=[];videos=[];motions=[];forms=[];media_ids=set();asset_log=[]
    for i,(sc,at) in enumerate(zip(p["scenes"],tim["scenes"])):
        form=sc.get("form",p.get("form"));st=at["start"];dt=at["end"]-st
        if form not in FORMS:raise ValueError(f"内置版式没有 {form}，自定义工程可直接交付 picture.mp4")
        forms.append(form);m="";section_class=form
        if form in ("field","document","product"):
            path=source_path(ep,sc)
            video,rel=asset(path,dest,{**sc,"_length":dt})
            source_key=digest(path)
            if source_key in media_ids:raise ValueError("同一原图或源视频已在另一镜使用："+sc["media"])
            media_ids.add(source_key)
            asset_log.append({"kind":"sha256","value":source_key})
            if sc.get("libraryPath"):asset_log.append({"kind":"library","value":sc["libraryPath"]})
            if form=="document" and video:raise ValueError("文件特写使用能读清的真实截图")
            if video:
                layer="frame-media" if form=="field" else "product-source"
                videos.append(f'<video class="clip {layer}" id="take{i}" data-start="{st:.6f}" data-duration="{dt:.6f}" data-track-index="3" src="{rel}" muted playsinline></video>')
                section_class+=" has-film"
            else:m=f'<img class="frame-media" src="{rel}" alt="">'
        sections.append(f'<section id="shot{i}" class="shot clip {section_class}" data-start="{st:.6f}" data-duration="{dt:.6f}" data-track-index="0" data-layout-allow-overlap>{markup(form,sc,m)}</section>')
        sel={"field":".field-copy","document":".doc-margin","compare":".lane","ledger":".bill-row","route":".stops li","product":".product-detail"}[form]
        motions.append(f'tl.fromTo("#shot{i} {sel}",{{y:26,opacity:.4}},{{y:0,opacity:1,stagger:.16,duration:.48,ease:"power2.out"}},{st+.03:.6f});')
    length=tim["duration"]
    page=(f'<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>{text(p["title"])}</title><style>{css}</style>'
          '<script src="assets/gsap.min.js"></script></head><body>'
          f'<main id="main" data-composition-id="main" data-width="1080" data-height="1920" data-fps="30" data-duration="{length:.6f}">'
          +''.join(videos)+''.join(sections)+'</main><script>const tl=gsap.timeline({paused:true});'+''.join(motions)+
          'window.__timelines={main:tl};</script></body></html>')
    (film/"index.html").write_text(page,"utf8")
    write(film/"hyperframes.json",{"paths":{"assets":"assets","components":"compositions/components","blocks":"compositions"}})
    write(ep/"picture-plan.json",dict(planSHA256=tim["planSHA256"],frames=round(length*30),forms=forms,assets=asset_log))
    print(film/"index.html")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("episode",type=Path)
    p.add_argument("--gsap",type=Path,default=Path("node_modules/gsap/dist/gsap.min.js"))
    a=p.parse_args();build(a.episode.resolve(),a.gsap.resolve())
