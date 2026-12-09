"""Project rendering shared by standalone, two-publication and four-publication production."""
from pathlib import Path
import os
import shutil
import sys

from science_history import FF, POLICY, REGISTRY, RepeatError, digest, key_for, postrender, prepare, read, save, transaction
from setup_workspace import env as runtime_env

KIT = Path(__file__).resolve().parent
WORKSPACE = KIT.parents[1]
SERIES = KIT.parent / "work/account-series/2025-2026"
SCRIPT = WORKSPACE / ".agents/skills/wanwuhui-science-video/scripts"
PYTHON = KIT / "runtime/python/python.exe"
POWERSHELL = KIT / "runtime/native/powershell/pwsh.exe"
RENDERER = KIT.parent / "work/hyperframes-tools/hyperframes.ps1"
GSAP = KIT.parent / "work/wx-video/assets/gsap.min.js"


def normalize(ep):
    plan=read(Path(ep)/"plan.json")
    if not plan.get("articleId") or any(not s.get("lines") for s in plan.get("scenes",[])):
        raise ValueError("制作计划缺少 articleId 或逐镜 lines；请准备完整计划，不自动改写原稿")
    return plan


def visual_project(ep):
    path = Path(ep) / "visual-project.json"
    if not path.is_file():
        raise ValueError("缺少逐镜作者工程 visual-project.json；请先完成画面设计，再开始配音或渲染")
    project = read(path)
    required = ("style", "name", "reason", "reference", "axes", "shots")
    if project.get("version") != 1 or any(not project.get(k) for k in required):
        raise ValueError("visual-project.json 缺少版本、风格、创作理由、参考或镜头")
    reference=project["reference"]
    if not isinstance(reference,dict) or any(not str(reference.get(k,"")).strip() for k in ("title","url","license")):
        raise ValueError("作者工程参考资料须提供 title、url 与 license")
    if not (str(reference["url"]).startswith("https://") or (reference["url"]=="local:original" and reference["license"]=="原创")):
        raise ValueError("参考资料 URL 须为 HTTPS，原创使用 local:original 并注明原创许可")
    if any(not project["axes"].get(k) for k in ("opening", "main", "reveal", "transition", "ending")):
        raise ValueError("作者工程缺少五项画面变化")
    shots = project["shots"]
    if len(shots) < 8 or len({s.get("id") for s in shots}) != len(shots):
        raise ValueError("作者工程至少需要八个唯一镜头")
    for shot in shots:
        if any(not shot.get(k) for k in ("id", "frames", "engine", "source", "composition", "framing", "scene", "move", "reason")):
            raise ValueError("作者工程镜头字段不完整")
        if not isinstance(shot["frames"], int) or not 90 <= shot["frames"] <= 150:
            raise ValueError("每个镜头应为 90 至 150 帧（30fps）")
    from science_picture_qc import validate_genre
    validate_genre(project,read(Path(ep)/"plan.json"),ep)
    return project


def choose_and_reserve(ep, plan, attempt=0):
    project = visual_project(ep)
    direction = dict(id=project["style"], name=project["name"], reason=project["reason"],
                     reference=project["reference"], axes=project["axes"])
    save(Path(ep)/"创作方向.json", direction)
    return direction


def require_sample_review(ep, project):
    folder=Path(ep)/"样张"; review_path=folder/"导演样张复核.json"
    if not review_path.is_file():
        raise ValueError("整片渲染前请完成三张样张及导演样张复核")
    review=read(review_path); samples=review.get("样张",[])
    if review.get("决定")!="进入整片渲染" or len(samples)!=3 or len({x.get("镜号") for x in samples})!=3:
        raise ValueError("导演复核须确认三张不同镜头样张进入整片渲染")
    shots={shot["id"]:shot for shot in project["shots"]}
    import io, subprocess
    from PIL import Image, ImageChops, ImageStat
    for sample in samples:
        sid=sample.get("镜号");shot=shots.get(sid);frame=sample.get("帧")
        if not shot or not isinstance(frame,int) or not 0<=frame<shot["frames"]:
            raise ValueError("样张镜号或帧号无效")
        image=folder/(sid+".png"); receipt=Path(ep)/"directed/shots"/(sid+".engine.json")
        if not image.is_file() or digest(image)!=sample.get("sha256") or not receipt.is_file():
            raise ValueError("样张文件、哈希或逐镜引擎记录缺失："+sid)
        evidence=read(receipt)
        movie=Path(ep)/"directed/shots"/(sid+".mp4")
        if not movie.is_file() or digest(movie)!=evidence.get("sha256") or evidence.get("engine")!=shot["engine"]:
            raise ValueError("样张对应的逐镜视频或引擎证据已变："+sid)
        source=Path(ep)/shot["source"]
        sources=[source] if source.is_file() else [p for p in source.rglob("*") if p.is_file()]
        if not sources or any(not p.is_relative_to(Path(ep)) or evidence.get("inputs",{}).get(p.relative_to(Path(ep)).as_posix())!=digest(p) for p in sources):
            raise ValueError("样张对应的镜头源码已变："+sid)
        data=subprocess.check_output([str(FF),"-v","error","-i",str(movie),"-vf",f"select=eq(n\\,{frame})","-frames:v","1","-f","image2pipe","-vcodec","png","-"])
        with Image.open(image) as given, Image.open(io.BytesIO(data)) as decoded:
            given=given.convert("RGB");decoded=decoded.convert("RGB")
            if given.size!=decoded.size or max(ImageStat.Stat(ImageChops.difference(given,decoded)).mean)>2:
                raise ValueError("样张与逐镜视频指定帧不一致："+sid)

    return review


def picture_plan(ep, project):
    import re
    ep=Path(ep); assets={}; shot_records=[]
    for shot in project["shots"]:
        receipt=read(ep/"directed/shots"/(shot["id"]+".engine.json"))
        code=ep/shot["source"]
        codefiles=[code] if code.is_file() else list(code.rglob("*"))
        text="\n".join(p.read_text("utf8",errors="ignore") for p in codefiles if p.is_file() and p.suffix.lower() in (".jsx",".tsx",".js",".ts",".html",".css"))
        for rel,sha in receipt.get("inputs",{}).items():
            path=Path(rel)
            if path.suffix.lower() not in (".png",".jpg",".jpeg",".webp",".svg",".mp4",".mov",".webm"):
                continue
            # Source may reference a literal path or use the shared Art/Live components.
            literal=path.name in text or rel in text
            match=re.fullmatch(re.escape(shot["id"])+r"-(set|action|plate|live)\.[^.]+",path.name,re.I)
            component=False
            if match:
                layer=match.group(1).lower()
                component=(bool(re.search(r"\bLive\b",text)) if layer=="live" else bool(re.search(r"layer\s*=\s*[\"']"+re.escape(layer)+r"[\"']",text)))
            if literal or component:
                actual=ep/rel
                if not actual.is_file() or digest(actual)!=sha: raise ValueError("镜头素材与引擎记录不符："+rel)
                item=assets.setdefault(rel,dict(path=rel,sha256=sha,shots=[]))
                item["shots"].append(shot["id"])
        shot_records.append(dict(id=shot["id"],engine=shot["engine"],source=shot["source"],frames=shot["frames"],engineEvidenceSHA256=digest(ep/"directed/shots"/(shot["id"]+".engine.json"))))
    record=dict(planSHA256=digest(ep/"plan.json"),visualProjectSHA256=digest(ep/"visual-project.json"),
                dimensions=[1080,1920],fps=30,frames=sum(x["frames"] for x in project["shots"]),shots=shot_records,assets=list(assets.values()))
    save(ep/"picture-plan.json",record)
    return record


def draw(ep, gsap=None):
    ep=Path(ep); project=visual_project(ep)
    require_sample_review(ep,project)
    from science_shot_render import build_picture
    result=build_picture(ep,ep/"picture.mp4")
    picture_plan(ep,project)
    return result


def align_mobile_cues(ep,plan,execute):
    from science_captions import prepare
    timing=read(ep/"timing.json")
    revised=prepare(ep,plan,timing)
    if revised["cues"]!=timing["cues"]:
        save(ep/"干声字幕对齐.json",dict(narrationSHA256=timing["narrationSHA256"],cues=revised["cues"]))
        save(ep/"timing.json",revised)


def render(ep,run, *, publish=False):
    ep=Path(ep).resolve()
    project=visual_project(ep)  # Must precede every audio or production action.
    plan=normalize(ep)
    env=runtime_env(); env["WW_MEDIA_ROOT"]=str(KIT/"materials")
    def execute(args):
        return run(args,env=env)
    choose_and_reserve(ep,plan)
    # Author's visuals are rendered and examined before any new speech is generated.
    draw(ep)
    from science_picture_qc import check
    check(ep,ep/"picture.mp4")
    if not (ep/"timing.json").is_file() or not (ep/"narration.wav").is_file():
        for name in ("record", "prepare"):
            execute([PYTHON,"-B",SCRIPT/"audio.py",name,ep])
    timing=read(ep/"timing.json")
    if timing.get("planSHA256")!=digest(ep/"plan.json") or timing.get("narrationSHA256")!=digest(ep/"narration.wav"):
        raise ValueError("现有旁白时间轴与文案或干声不一致，请先更新作者工程及录音")
    if sum(s["frames"] for s in project["shots"]) != round(30*timing["duration"]):
        raise ValueError("逐镜帧数与旁白时间轴不一致，请调整作者工程")
    align_mobile_cues(ep,plan,execute)
    if not (ep/"music.wav").is_file() or not (ep/"配乐创作.json").is_file():
        from science_score import compose
        from science_treatments import rank_score
        score=compose(ep,plan,read(ep/"timing.json"))
        rank_score(ep,score,read(ep/"timing.json"))
    execute([PYTHON,"-B",SCRIPT/"finish.py",ep])
    check(ep,ep/"成片.mp4")
    import sqlite3
    from contextlib import closing
    registry=ep/"创作登记.sqlite3"
    with closing(sqlite3.connect(REGISTRY)) as source, closing(sqlite3.connect(registry)) as target:
        source.backup(target)
    result=postrender(ep,ep/"成片.mp4",ep/"music.wav",registry=registry)
    if publish:
        result=postrender(ep,ep/"成片.mp4",ep/"music.wav",registry=REGISTRY)
    return result


def series_delivery(ep):
    """Write the series receipt only for normal production. Project-only review never calls this."""
    import re
    from science_history import require_delivery
    require_delivery(ep/"成片.mp4")
    plan=read(ep/"plan.json");proof=read(ep/"验收.json");direction=read(ep/"创作方向.json")
    target_dir=KIT.parent/"outputs/公众号系列/2025-2026"/plan["account"]
    target_dir.mkdir(exist_ok=True,parents=True)
    safe=re.sub(r'[<>:"/\\|?*\x00-\x1f]','',plan["title"]).strip(". ")
    dest=target_dir/f'{int(plan["number"]):03}-{plan["date"]}-{safe}.mp4'
    import tempfile
    for src,target in ((ep/"成片.srt",dest.with_suffix(".srt")),(ep/"成片.mp4",dest)):
        with tempfile.NamedTemporaryFile(dir=target.parent,delete=False) as f:
            tmp=Path(f.name)
        try:
            shutil.copyfile(src,tmp)
            os.replace(tmp,target)
        finally:
            tmp.unlink(missing_ok=True)
    queue=read(SERIES/"公众号制作队列.json")
    from material import produced
    ids=[row.get("累计成片序号",0) for b in queue.values() for row in b["文章"] if produced(row)]
    number=next((r.get("累计成片序号") for r in queue[plan["account"]]["文章"] if r["序号"]==plan["number"]),None) or max(ids+[0])+1
    engines=sorted({shot["engine"] for shot in read(ep/"visual-project.json")["shots"]})
    edition={"name":direction.get("name",direction["id"]),"seriesNumber":number,"selection":POLICY,"engine":engines}
    save(ep/"风格断点.json",edition)
    save(ep/"delivery.json",dict(file=str(dest),duration=proof["duration"],source=plan["source"]))
    save(ep/"verified.json",dict(proof,video=dest.name,size=dest.stat().st_size,edition=edition,renderEngine=engines,voiceName=proof["voice"]))


if __name__=="__main__":
    import argparse
    import subprocess
    p=argparse.ArgumentParser()
    p.add_argument("episode",type=Path)
    p.add_argument("--series-delivery",action="store_true")
    a=p.parse_args()
    sys.path.insert(0,str(SERIES))
    render(a.episode,lambda args,env:subprocess.run(list(map(str,args)),env=env,check=True),publish=a.series_delivery)
    if a.series_delivery:
        series_delivery(a.episode)

