"""Project-local utilities. All commands accept absolute project paths."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
        tmp = Path(f.name)
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1048576), b""):
            h.update(chunk)
    return h.hexdigest()


def binary(name):
    override = os.environ.get("WW_" + name.upper(), "")
    exe = override or shutil.which(name)
    if not exe and name == "ffprobe" and os.environ.get("WW_FFMPEG"):
        video = Path(os.environ["WW_FFMPEG"])
        sibling = video.with_name("ffprobe" + video.suffix)
        if sibling.is_file():
            exe = str(sibling)
    if not exe or not Path(exe).is_file():
        raise SystemExit(f"找不到 {name}。将它放入 PATH 或设置 WW_{name.upper()} 为可执行文件路径。")
    return str(Path(exe).resolve())


def run(args, **kwargs):
    return subprocess.run([str(a) for a in args], check=True, **kwargs)


def probe(path):
    return json.loads(subprocess.check_output([binary("ffprobe"), "-v", "error", "-show_streams",
                                               "-show_format", "-of", "json", str(path)]))


def duration(path):
    return float(probe(path)["format"]["duration"])


def load_plan(ep, production=False):
    p = read(ep / "plan.json")
    if not p.get("title") or not p.get("scenes"):
        raise ValueError("plan.json 需要 title 和 scenes")
    for sc in p["scenes"]:
        if not isinstance(sc.get("lines"), list) or not sc["lines"] or any(not isinstance(x, str) or not x.strip() for x in sc["lines"]):
            raise ValueError("每个场景的 lines 填一至数句完整口语。")
    if len(p["scenes"][0]["lines"]) != 1:
        raise ValueError("首镜单独录一句完整钩子")
    if production:
        from factory_endings import ending_route, valid_ending, default_ending
        topic=p['title']+' '+ ' '.join(line for sc in p['scenes'][:-1] for line in sc['lines'])
        route=ending_route(topic)
        closing=''.join(p['scenes'][-1]['lines'])
        if not valid_ending(closing,route):
            raise ValueError('新制或重制的片尾须符合主题：'+default_ending(route))
    return p


def lines(plan):
    return [line for sc in plan["scenes"] for line in sc["lines"]]
