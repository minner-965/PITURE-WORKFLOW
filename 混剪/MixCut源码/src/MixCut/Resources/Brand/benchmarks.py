"""Import reference-only media and extract an editable time-aligned template."""

import json
import math
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
from pathlib import Path
from store import BIN, DATA, FACTORY, NATIVE, PROMPTS, TYPES, atomic, dump, load_ref, save_ref, sha
from model import STRING, arr, obj, one, progress
import benchmark_template as contract

VIDEO = {".mp4", ".mov", ".mkv", ".webm", ".m4v"}


def media(tool, args, timeout=1200):
    result = subprocess.run(
        [BIN / (tool + ".exe"), *map(str, args)],
        capture_output=True,
        timeout=timeout,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if result.returncode:
        raise ValueError(tool + "：" + result.stderr.decode("utf-8", "replace")[-900:])
    return result


def probe(path):
    raw = media(
        "ffprobe", ["-v", "error", "-show_entries", "format=duration:stream=codec_type", "-of", "json", path]
    )
    doc = json.loads(raw.stdout)
    kinds = {s["codec_type"] for s in doc["streams"]}
    duration = float(doc["format"].get("duration", 0))
    if not math.isfinite(duration) or duration <= 0.15:
        raise ValueError("媒体没有有效时长")
    return duration, kinds


def existing_native_ids(path, digest):
    native = Path(os.environ.get("MIXCUT_CONTENT_NATIVE_DB", NATIVE / "mixcut.db"))
    if not native.is_file():
        return []
    size = path.stat().st_size
    ids = []
    with sqlite3.connect(native.resolve().as_uri() + "?mode=ro", uri=True) as index:
        for key, source in index.execute("SELECT Id,LocalPath FROM Videos"):
            file = Path(source)
            if file.is_file() and file.stat().st_size == size and sha(file) == digest:
                ids.append(key)
    return ids


def import_video(db, path, meta=None):
    path = Path(path).resolve(strict=True)
    if path.suffix.lower() not in VIDEO:
        raise ValueError("请选择视频文件")
    digest = sha(path)
    already = db.execute("SELECT 1 FROM refs WHERE id=?", (digest,)).fetchone()
    if already:
        return load_ref(db, digest), False
    duration, types = probe(path)
    if "video" not in types:
        raise ValueError("文件没有视频轨道")
    meta = (
        meta
        if meta is not None
        else (
            json.loads(path.with_suffix(".json").read_text("utf-8-sig"))
            if path.with_suffix(".json").exists()
            else {}
        )
    )
    if not isinstance(meta, dict):
        raise ValueError("同名元数据文件应为 JSON 对象")
    dest = DATA / "references" / digest
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / ("reference" + path.suffix.lower())
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        staged = Path(tmp) / target.name
        shutil.copyfile(path, staged)
        if sha(staged) != digest:
            raise ValueError("文件在导入时发生变化，请重试")
        thumb = Path(tmp) / "preview.jpg"
        media(
            "ffmpeg",
            [
                "-v",
                "error",
                "-ss",
                min(duration / 4, 1),
                "-i",
                staged,
                "-frames:v",
                1,
                "-vf",
                "scale=200:-2",
                "-y",
                thumb,
            ],
        )
        ref = {
            "title": meta.get("title") or path.stem,
            "meta": meta,
            "path": str(target),
            "thumbnail": str(dest / "preview.jpg"),
            "duration": duration,
            "audio": "audio" in types,
            "bytes": staged.stat().st_size,
            "native_ids": existing_native_ids(staged, digest),
            "status": "待分析",
            "cues": [],
            "template": None,
        }
        with db:
            added = db.execute(
                "INSERT OR IGNORE INTO refs VALUES(?,0,?,?)", (digest, ref["title"], dump(ref))
            ).rowcount
            if added:
                os.replace(staged, target)
                if thumb.is_file():
                    os.replace(thumb, dest / "preview.jpg")
                if path.with_suffix(".srt").is_file():
                    shutil.copyfile(path.with_suffix(".srt"), dest / "captions.srt")
                atomic(target.with_suffix(".json"), json.dumps(meta, ensure_ascii=False, indent=2))
    return load_ref(db, digest), bool(added)


def timecode(value):
    h, m, s = value.strip().replace(",", ".").split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def read_srt(path, duration):
    body = Path(path).read_text("utf-8-sig").strip()
    result = []
    for group in re.split(r"\r?\n[ \t]*\r?\n", body):
        lines = group.splitlines()
        i = next((i for i, line in enumerate(lines) if "-->" in line), None)
        if i is None:
            continue
        a, b = [timecode(slot.split()[0]) for slot in lines[i].split("-->")]
        words = "".join(lines[i + 1 :]).strip()
        if 0 <= a < min(b, duration) and words:
            result.append({"start": a, "end": min(b, duration), "text": words})
    return sorted(result, key=lambda item: item["start"])


def cues_for(ref, subtitle=None):
    video = Path(ref["path"])
    duration = ref["duration"]
    folder = video.parent
    cached = folder / "captions.srt"
    cues = None
    source = "无音轨"
    if subtitle:
        cues = read_srt(subtitle, duration)
        if not cues:
            raise ValueError("字幕文件中没有与原片时间相符的字幕")
        source = "导入字幕"
    elif ref.get("transcript_source") and ref.get("cues") is not None:
        cues, source = ref["cues"], ref["transcript_source"]
    elif cached.exists():
        cues, source = read_srt(cached, duration), "已有字幕"
    if os.environ.get("MIXCUT_CONTENT_NATIVE_MEDIA") == "1":
        import sys
        transcribe = ref["audio"] and cues is None
        print(dump({"benchmark_media": {"id": ref["id"], "path": str(video), "duration": duration,
                                        "transcribe": transcribe}}), flush=True)
        result = json.loads(sys.stdin.readline())
        if "error" in result:
            raise ValueError(result["error"])
        return (result["cues"] if transcribe else (cues or []), result["cuts"],
                "MixCut Whisper" if transcribe else source)
    progress("检测对标原片的镜头切换")
    log = media(
        "ffmpeg",
        [
            "-hide_banner",
            "-nostats",
            "-i",
            video,
            "-an",
            "-vf",
            "scale=200:-2,select='gt(scene,0.30)',showinfo",
            "-f",
            "null",
            "-",
        ],
    ).stderr
    cuts = [float(t) for t in re.findall(rb"pts_time:\s*([\d.]+)", log)]
    cuts = [c for c in sorted(set(cuts)) if 0.1 < c < duration - 0.1]
    if ref["audio"] and cues is None:
        progress("正在用 Whisper 识别对标原片口播")
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            # The factory transcription entry point already stages ASCII arguments for whisper.cpp on Windows.
            process = subprocess.run(
                [
                    FACTORY / "tools/python/python.exe",
                    "-B",
                    "-X",
                    "utf8",
                    FACTORY / "scripts/start.py",
                    "transcribe",
                    video,
                    tmp,
                ],
                cwd=FACTORY,
                capture_output=True,
                timeout=3600,
                creationflags=subprocess.CREATE_NO_WINDOW,
                env=dict(
                    os.environ,
                    PYTHONPATH=os.pathsep.join(map(str, [FACTORY / "tools/pylib", FACTORY / "scripts"])),
                ),
            )
            if process.returncode:
                raise ValueError("工厂语音识别失败：" + process.stderr.decode("utf-8", "replace")[-800:])
            cues = read_srt(Path(tmp) / (video.stem + ".srt"), duration)
            source = "Whisper"
    return cues or [], cuts, source


def text_at(cues, start, end):
    pieces = []
    for cue in cues:
        a, b, text = cue["start"], cue["end"], cue["text"]
        if b <= start or a >= end or not text or b <= a:
            continue
        # Distribute an SRT cue that straddles a boundary without losing or repeating text.
        first = max(0, math.ceil((start - a) / (b - a) * len(text) - 0.5))
        last = min(len(text), math.ceil((end - a) / (b - a) * len(text) - 0.5))
        pieces.append(text[first:last])
    return "".join(pieces)


def suspect_transcript(cues):
    """Quarantine characteristic ASR hallucinations, not an assertion of silence."""
    lines = [re.sub(r"[\s，。！？、,.!?]+", "", str(c.get("text", ""))) for c in cues]
    lines = [s for s in lines if s]
    boilerplate = ("字幕志愿者", "字幕由", "请不吝点赞订阅转发打赏支持", "明镜与点点栏目", "优优独播剧场", "MINGPAO")
    if lines and any(any(p.lower() in s.lower() for p in boilerplate) for s in lines):
        return "疑似背景音或字幕署名混入识别结果，请人工核实"
    if lines and all(any(p in s for p in boilerplate) for s in lines):
        return "疑似语音识别幻觉：字幕仅含常见片尾或字幕署名，请人工核实"
    if len(lines) >= 4 and max(lines.count(s) for s in set(lines)) / len(lines) >= 0.8:
        return "疑似语音识别幻觉：字幕大量重复，请人工核实"
    return ""


def limited_structure(ref, shots):
    """An explicitly provisional timeline when neither speech nor images are available."""
    duration = ref["duration"]
    a, b = duration / 3, duration * 2 / 3
    unknown = "证据有限，待人工核实"
    return dict(name=ref["title"] + " · 待核实结构", total_duration=duration,
                hook=dict(start=0, end=a, techniques=["其他"], pattern=unknown),
                middle=[dict(start=a, end=b, purpose=unknown, visual_type=unknown, pattern=unknown)],
                ending=dict(start=b, end=duration, cta_type=unknown, pattern=unknown),
                rhythm=dict(avg_shot_seconds=round(duration / len(shots), 6), subtitle_style="待核实", has_presenter=False),
                summary="无可靠口播及画面证据；分段仅为均分草稿，手法和结尾均待核实。")


def repair_timing(value, duration, shots, cues, model):
    """Preserve aligned units when only the ending is invalid; reject ambiguous repairs."""
    try:
        contract._check(value)
    except contract.fastjsonschema.JsonSchemaException as exc:
        raise ValueError("结构模板格式错误：" + exc.message) from exc
    if any(not s.strip() for s in contract.strings(value)):
        raise ValueError("模板文字不能为空")
    units = value["middle"]
    weights = [u["end"] - u["start"] for u in units]
    if not all(math.isfinite(w) and w > 0 for w in weights):
        raise ValueError("中段原始时长无效，无法按比例修复")
    a = value["hook"]["end"]
    cursor = a
    aligned = math.isfinite(a) and 0 < a < duration and abs(value["hook"]["start"]) < 0.00001
    for unit in units:
        aligned = aligned and abs(unit["start"] - cursor) < 0.00001 and unit["end"] <= duration + 0.00001
        cursor = unit["end"]
    ending = value["ending"]
    if not aligned or abs(cursor - duration) > 0.055 or ending["start"] < ending["end"]:
        raise ValueError("模型时间轴无法可靠修复，请重新提取并人工核对")
    cuts = sorted({float(s["start"]) for s in shots[1:]
                   if math.isfinite(float(s["start"])) and a < float(s["start"]) < duration - 0.0001})
    cue_points = sorted({float(c[k]) for c in cues for k in ("start", "end")
                         if math.isfinite(float(c[k])) and a < float(c[k]) < duration - 0.0001})
    # Prefer the start of the final middle unit, when backed by an actual cut or subtitle boundary.
    target = units[-1]["start"] if len(units) > 1 else duration
    candidates = [p for p in cuts if p <= target + 0.055]
    evidence = "镜头切点"
    if not candidates:
        candidates = [p for p in cue_points if p <= target + 0.055]
        evidence = "字幕边界"
    if not candidates and len(shots) == 1:
        candidates = [(a + duration) / 2]
        evidence = "单镜头内部分点"
    if not candidates:
        raise ValueError("缺少可用片尾边界，请人工核对")
    b = candidates[-1]
    preserved, moved = [], []
    for unit in units:
        if unit["start"] >= b - 0.00001:
            moved.append(unit)
        else:
            if unit["end"] > b:
                moved.append(dict(unit))
                unit["end"] = b
            preserved.append(unit)
    if not preserved:
        raise ValueError("修复会移除全部中段，请人工核对")
    value["middle"] = preserved
    ending.update(start=b, end=duration)
    if moved:
        ending["pattern"] += "；片尾相关原中段线索（待核对）：" + "；".join(u["pattern"] for u in moved)
    value["summary"] = "片尾边界已按" + evidence + "修订，片尾内容待人工核对。 " + value["summary"]
    contract.validate(value, duration)
    return {"method": evidence, "hook_end": a, "ending_start": b,
            "middle": "保留原中段时间，仅截断或转移片尾相交部分，待人工核对"}


def normalize_model_techniques(value):
    """Deduplicate valid model tags without accepting malformed or unknown labels."""
    hook = value.get("hook")
    tags = hook.get("techniques") if isinstance(hook, dict) else None
    if isinstance(tags, list) and all(isinstance(t, str) and t in contract.TECHNIQUES for t in tags):
        hook["techniques"] = list(dict.fromkeys(tags))


def validate_template(t, duration):
    a, b = float(t["hook_end"]), float(t["ending_start"])
    if not (0 < a < b < duration):
        raise ValueError("三段边界须依次递增，并落在视频时长内")
    if any(not str(t.get(k) or "").strip() for k in ("name", "hook", "ending", "summary", "rhythm")):
        raise ValueError("请填写模板名称、钩子手法、结尾手法、结构摘要和节奏")
    units = t.get("units")
    if not isinstance(units, list) or not units:
        raise ValueError("至少保留一个中段卖点单元")
    for unit in units:
        if not all(
            isinstance(unit.get(k), str) and unit[k].strip() for k in ("purpose", "pattern", "visual")
        ):
            raise ValueError("卖点单元须填作用、话术和画面类型")
        weight = float(unit.get("weight", 1))
        if not math.isfinite(weight) or weight <= 0:
            raise ValueError("卖点单元的时长权重应大于零")


def timeline(ref, t):
    duration = ref["duration"]
    bounds = [0, float(t["hook_end"]), float(t["ending_start"]), duration]
    units = t["units"]
    total = sum(max(0.01, float(u.get("weight", 1))) for u in units)
    cursor = bounds[1]
    for i, u in enumerate(units):
        end = (
            bounds[2]
            if i == len(units) - 1
            else cursor + (bounds[2] - bounds[1]) * max(0.01, float(u.get("weight", 1))) / total
        )
        u.update(start=cursor, end=end)
        cursor = end
    t["original"] = [text_at(ref["cues"], a, b) for a, b in zip(bounds, bounds[1:])]
    return t


def shot_evidence(ref, cues, cuts, model):
    duration = ref["duration"]
    bounds = [0, *sorted({x for x in cuts if math.isfinite(x) and 0.05 < x < duration - 0.05}), duration]
    shots = [dict(start=a, end=b, text=text_at(cues, a, b), frame_time=(a + b) / 2)
             for a, b in zip(bounds, bounds[1:])]
    vision = bool(model.bridge and os.environ.get("MIXCUT_CONTENT_VISION") == "1")
    captions = model.caption_shots(ref, shots) if not vision and getattr(model, "can_caption", False) else None
    if captions:
        if len(captions) != len(shots):
            raise ValueError("关键帧描述数量与镜头数量不一致")
        if not any(str(c).strip().lower() not in ("", "unknown", "未知", "无法识别") for c in captions):
            captions = None
    if captions:
        for shot, caption in zip(shots, captions):
            shot["visual"] = str(caption)
    definitions = (PROMPTS / "segment_types_definition.md").read_text("utf-8-sig")
    fields = {"type": one(TYPES)}
    if vision:
        fields.update(visual=STRING, presenter={"type": "boolean"}, subtitle_style=STRING)
    per_call = 6 if vision else 18
    for offset in range(0, len(shots), per_call):
        group = shots[offset:offset + per_call]
        keys = [f"S{i+offset+1}" for i in range(len(group))]
        schema = obj(**{k: obj(**fields) for k in keys})
        script = {k: [round(s["start"], 3), round(s["end"], 3), s["text"][:480]]
                  for k, s in zip(keys, group)}
        prompt = ("给每个已切好的镜头标注一个最合适的广告语义类型。使用语境判断镜头作用。"
                  "无证据时用过渡。素材标题只供理解背景。\n" + definitions
                  + "\n片名：" + ref["title"] + "\n镜头时间及口播：" + dump(script))
        if vision:
            prompt += "\n图片与镜头依次对应。逐图客观描述画面、是否可见真人和字幕样式。"
        elif captions:
            prompt += ("\n以下机器描述可能不完整或有误，只是待核实线索；不要引用描述中的文字、品牌，"
                       "不要把不确定细节当作事实：" + dump({k: s["visual"] for k, s in zip(keys, group)}))
        progress(f"镜头分类 {offset + 1}–{offset + len(group)} / {len(shots)}")
        frames = [{"id": ref["id"], "path": ref["path"], "time": s["frame_time"]} for s in group]

        def check(answer):
            if set(answer) != set(keys):
                raise ValueError("请按镜头编号逐条填写分类")
            for value in answer.values():
                if value["type"] not in TYPES:
                    raise ValueError("请选择有效的语义类型")
                if vision and (not isinstance(value["visual"], str) or not value["visual"].strip()
                               or type(value["presenter"]) is not bool or not isinstance(value["subtitle_style"], str)):
                    raise ValueError("画面描述、真人出镜及字幕信息不完整")

        answer = model.ask(prompt, schema, check, frames=frames if vision else None)
        for key, shot in zip(keys, group):
            shot.update(answer[key])
            if not vision and not captions:
                shot["visual"] = ""
    return shots, "关键帧" if vision else "本机关键帧描述" if captions else "文本"


def compact_shots(shots, model):
    rows = [[round(s["start"], 3), round(s["end"], 3), s["type"], s["text"], s["visual"],
             s.get("subtitle_style", "")] for s in shots]
    # Each model call stays bounded. Long recordings keep both ends and all intervening groups.
    text = dump(rows)
    if len(text) <= 5200:
        return text
    windows, pending, size = [], [], 0
    for row in rows:
        length = len(dump(row))
        if pending and size + length > 3200:
            windows.append(pending)
            pending, size = [], 0
        pending.append(row)
        size += length
    if pending:
        windows.append(pending)
    summaries = []
    for group in windows:
        note = model.ask("按时间简述这组镜头的主要手法、转折、字幕线索和结尾，120 字内。\n" + dump(group), obj(note=STRING))
        summaries.append([group[0][0], group[-1][1], note["note"][:180]])
    return dump(summaries)


def extract(db, ref, model, subtitle=None):
    cues, cuts, source = cues_for(ref, subtitle)
    diagnostic = ref.get("transcript_diagnostic") if not subtitle else None
    reason = suspect_transcript(cues) if not subtitle and source != "导入字幕" else ""
    if reason:
        diagnostic = {"source": source, "reason": reason, "cues": cues}
        cues = []
        source = "疑似识别幻觉，待核实"
    duration = ref["duration"]
    shots, visual_source = shot_evidence(ref, cues, cuts, model)
    vision = visual_source == "关键帧"
    visual_evidence = visual_source != "文本"
    avg = round(duration / len(shots), 6)
    evidence = compact_shots(shots, model)
    prompt = (PROMPTS / "benchmark_structure.md").read_text("utf-8-sig")
    prompt += (f"\n原片时长 {duration} 秒，平均每镜头 {avg} 秒。片名仅供参考：{ref['title']}。"
               "\n行依次是开始、结束、镜头类型、口播、画面描述、字幕线索。\n" + evidence)
    if not visual_evidence:
        prompt += "\n本次仅有文本与实测切点，画面细节留待人工核实。"
    elif visual_source == "本机关键帧描述":
        prompt += ("\n本机视觉描述只是可能出错的线索，不要引用其中的文字或品牌，"
                   "不要判断真人是否出镜和字幕样式；画面细节和手法均须标明待核实。")
    if not cues:
        prompt += "\n没有可靠口播，不得声称听到台词或口头引导；不能确认的引导方式写待核实。"
    progress("按镜头和口播提取钩子、中段、结尾")
    repair = {}
    def check(value):
        normalize_model_techniques(value)
        # The probe is authoritative. Some providers round measured times to a frame.
        if not math.isfinite(value["ending"]["end"]) or abs(value["ending"]["end"] - duration) > 0.055:
            raise ValueError(f"结尾需要覆盖全片，ending.end 应为 {duration}")
        value["total_duration"] = duration
        value["ending"]["end"] = duration
        value["rhythm"]["avg_shot_seconds"] = avg
        try:
            contract.validate(value, duration)
        except ValueError as error:
            if not str(error).startswith("时间轴需连续"):
                raise
            repair.update(repair_timing(value, duration, shots, cues, model))

    prompt += "\n模板名称应结合片名主题和实际手法，便于区分不同视频，避免通用名称。"
    if not cues and not visual_evidence:
        structure = limited_structure(ref, shots)
    else:
        structure = model.ask(prompt, contract.SCHEMA, check)
    if structure["name"] in ("短视频广告结构分析", "结构模板", "短视频结构模板"):
        structure["name"] = ref["title"] + " · " + "、".join(structure["hook"]["techniques"])
    if visual_source == "本机关键帧描述":
        clauses = re.split(r"[，。；！？]", structure["summary"])
        clauses = [s.strip() for s in clauses if s.strip() and not any(k in s for k in ("真人", "出镜", "字幕"))]
        structure["summary"] = ("本机画面描述可能有误，字幕和出镜待人工核实。 "
                                + "。".join(clauses))
        if not cues:
            structure["summary"] = "无可靠口播；画面与手法均为待核实推测。 " + structure["summary"]
    rhythm = structure["rhythm"]
    rhythm["has_presenter"] = any(s.get("presenter") for s in shots)
    if not vision:
        rhythm["subtitle_style"] = "待核实"
    structure = contract.abstract_source_details(structure, ref, cues, model)
    contract.validate(structure, duration)
    ref.update(cues=cues, cuts=[s["start"] for s in shots[1:]], shots=shots, transcript_source=source,
               visual_source=visual_source, structure=structure,
               transcript_diagnostic=diagnostic, timing_repair=repair or None,
               status="已提取模板")
    editor = contract.editor(structure, vision)
    editor["original"] = [text_at(cues, p["start"], p["end"]) for p in
                          [structure["hook"], {"start": editor["hook_end"], "end": editor["ending_start"]}, structure["ending"]]]
    ref["template"] = editor
    return save_ref(db, ref)
