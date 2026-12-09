"""Check the released movies against their original corner labels and accepted copy."""
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont


audit = Path(__file__).resolve().parent
scope = audit.parent
read = lambda path: json.loads(path.read_text(encoding="utf-8-sig"))
ffmpeg = scope.parents[1] / "hyperframes-tools/ffmpeg/bin/ffmpeg.exe"
boxes = read(audit / "角标原位置.json")
rows = read(audit / "本批清单.json")
voice = read(scope / "旁白方案.json")
expected_id = "5aa317e6"


def audio_hash(path):
    return subprocess.check_output([
        str(ffmpeg), "-v", "error", "-i", str(path), "-map", "0:a:0", "-c", "copy",
        "-f", "hash", "-hash", "sha256", "-"
    ]).decode("ascii").strip()


def sample_frames(path, timing):
    numbers = [round((scene["start"] + scene["duration"] * .54) * 30)
               for scene in timing["scenes"]]
    condition = "+".join(f"eq(n\\,{n})" for n in numbers)
    data = subprocess.check_output([
        str(ffmpeg), "-v", "error", "-threads", "1", "-i", str(path),
        "-map", "0:v:0", "-filter_threads", "1", "-vf", f"select={condition},format=gray",
        "-fps_mode", "passthrough", "-threads", "1", "-f", "rawvideo", "-"
    ])
    return np.frombuffer(data, dtype=np.uint8).reshape(len(numbers), 1920, 1080)


def horizontal_edges(frame, rect):
    x1, y1, x2, y2 = rect
    patch = frame[y1:y2, x1:x2].astype(np.int16)
    return int((np.abs(np.diff(patch, axis=1)) > 24).sum())


def subtitle_text(path):
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    return [line for line in lines if line.strip() and "-->" not in line and not line.isdigit()]


def check_subtitle_times(ep, movie, proof):
    timing = read(ep / "timing.json")
    cues = [c for scene in timing["scenes"] for c in scene["captions"]]
    pairs = re.findall(r"^(\d{2}:\d{2}:\d{2},\d{3}) --> (\d{2}:\d{2}:\d{2},\d{3})$",
                       movie.with_suffix(".srt").read_text("utf-8-sig"), re.M)
    def millis(stamp):
        hours, minutes, seconds, tail = map(int, re.split("[:,]", stamp))
        return ((hours * 60 + minutes) * 60 + seconds) * 1000 + tail
    actual = [(millis(a), millis(b)) for a, b in pairs]
    expected = [(round(c["start"] * 1000), round(c["end"] * 1000)) for c in cues]
    assert actual == expected and all(a < b for a, b in actual)
    assert actual[0][0] >= 0 and actual[-1][1] <= round(proof["duration"] * 1000)
    assert all(a[1] <= b[0] for a, b in zip(actual, actual[1:]))
    html = (ep / "film/index.html").read_text("utf-8")
    layer = re.findall(r'<p\b[^>]*?id="caption\d+"[^>]*?data-start="([\d.]+)" data-duration="([\d.]+)"', html)
    assert len(layer) == len(cues)
    for (start, duration), cue in zip(layer, cues, strict=True):
        assert abs(float(start) - cue["start"]) < .000002
        assert abs(float(start) + float(duration) - cue["end"]) < .000002
    if proof["renderEngine"] == "Remotion":
        frames = [(c["start"], c["end"]) for c in read(ep / "render-spec.json")["captions"]]
        assert frames == [(round(c["start"] * 30), round(c["end"] * 30)) for c in cues]
    return len(cues)


def inspect(item):
    ep = scope / item["episode"]
    old = audit / ep.name
    movie = Path(item["film"])
    proof = read(ep / "verified.json")
    if (proof.get("voiceProfileID") != expected_id or proof.get("narrationTempo") != 1.1
            or proof.get("publicationDateLabels") is not False
            or not movie.is_file() or movie.stat().st_size != proof["size"]):
        return None
    digest = hashlib.sha256(movie.read_bytes()).hexdigest()
    receipt = old / "声音与角标核验.json"
    count = check_subtitle_times(ep, movie, proof)
    if receipt.is_file():
        cached = read(receipt)
        if cached.get("videoSHA256") == digest and cached.get("subtitleCues") == count:
            return cached
    assert digest != item["oldVideoSHA256"]
    recorded = read(ep / voice["takeDirectory"] / "voice-manifest.json")
    assert (recorded["voice"], recorded["engine"], recorded["profileID"]) == ("杨平", "moss-tts-nano", expected_id)
    assert recorded["referenceSHA256"] == voice["referenceSHA256"]
    assert recorded["signature"] == proof["voiceSignature"]
    assert proof["mixCorrelation"] > .96 and proof["musicSideCorrelation"] > .75
    assert proof["openerSeconds"] <= 3.05 and 30 <= proof["duration"] <= 50
    assert proof["dimensions"] == [1080, 1920] and proof["frameRate"] == "30/1"
    assert proof["encodedAudio"] == ["aac", 2, "48000"]
    assert proof["edition"]["seriesNumber"] == item["number"]
    assert (ep / "source-lines.txt").read_text("utf-8-sig").splitlines() == (old / "original-source-lines.txt").read_text("utf-8-sig").splitlines()
    assert subtitle_text(movie.with_suffix(".srt")) == subtitle_text(old / "original.srt")
    assert audio_hash(movie) != audio_hash(old / "original.mp4")
    before = sample_frames(old / "original.mp4", read(old / "original-timing.json"))
    after = sample_frames(movie, read(ep / "timing.json"))
    letters = []
    for i, (original, revised) in enumerate(zip(before, after, strict=True)):
        for place, rect in boxes[ep.name][i].items():
            a = horizontal_edges(original, rect)
            b = horizontal_edges(revised, rect)
            letters.append(dict(scene=i + 1, position=place, originalEdges=a, revisedEdges=b))
            assert a > 55 and b < .55 * a, (ep.name, i + 1, place, a, b)
    checked = dict(number=item["number"], episode=ep.name, title=item["title"],
                   videoSHA256=digest, voice=recorded["voice"], profileID=expected_id,
                   duration=proof["duration"], opener=proof["openerSeconds"], tempo=proof["narrationTempo"], subtitleCues=count,
                   edition=proof["edition"]["name"], measurements=letters)
    receipt.write_text(json.dumps(checked, ensure_ascii=False, indent=2), "utf-8")
    return checked


def make_sheet():
    sheet = Image.new("RGB", (1168, 918), "#192325")
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 16)
    positions = [1, 1, 3, 4, 1, 1, 4, 4, 1, 1]
    for i, row in enumerate(rows):
        ep = scope / row["episode"]
        image = Image.open(ep / "verified-frames.jpg").convert("RGB")
        x, y = 9 + i % 5 * 230, 6 + i // 5 * 454
        start = positions[i] * 223
        sheet.paste(image.crop((start, 0, start + 223, 397)), (x, y))
        style = read(ep / "verified.json")["edition"]["name"]
        draw.text((x + 3, y + 399), f"{row['number']:03}  {style}", font=font, fill="#f4efe4")
        draw.text((x + 3, y + 424), row["title"], font=font, fill="#b6c9c6")
    temp = audit / "新版画面对照.tmp.jpg"
    sheet.save(temp, quality=92)
    temp.replace(scope / "本批画面对照.jpg")


results = [entry for row in rows if (entry := inspect(row)) is not None]
print("已逐镜核验", len(results), "条", [r["number"] for r in results], flush=True)
if "--final" in sys.argv:
    assert len(results) == 10
    assert len({r["edition"] for r in results}) == 10
    history = scope / "历史批次/016-025.json"
    batch = read(history if history.is_file() else scope / "制片批次.json")
    assert batch["status"] == "complete" and batch["published"] == batch["plannedSources"]
    make_sheet()
    print("角标复核位置", sum(len(r["measurements"]) for r in results))
