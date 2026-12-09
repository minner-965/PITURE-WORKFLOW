"""Build a WHFactory 'mixcut_adapter' request (the engine MixCut uses for title, captions, logo and music)
for one finished AnimateSwap clip.

Subtitle screens follow MixCut's own rule (src/MixCut/Resources/Brand/v2_video.py `_subtitle_screens`):
split at punctuation, merge short clauses up to 18 chars, one line per screen. Screen times come from
whisper character timestamps of the actual dub (srt made with `whisper-cli -ml 1`).

usage: python make_factory_request.py --video CLIP.mp4 --narration DUB_WITH_PAUSE.wav --script SCRIPT.txt
       --chars DUB_CHARS.srt --title-lines 第一行 第二行 --focus 重点词 [--bgm MUSIC.mp3] --out FINAL.mp4 --request REQ.json
Without --bgm the track is picked by MixCut's own rule (content/music_rotation.reserve_music) on an in-memory copy of its
database, so the MixCut rotation history is not changed.
"""
import argparse, difflib, hashlib, json, math, re, sqlite3, subprocess, sys
from pathlib import Path

FPS = 25
FP = r"F:\codex\WHFactory\project\work\mixcut-windows-main\publish\bin\ffprobe.exe"
PUNCT = "，。！？；：、,.!?;:"


def duration(path):
    return float(subprocess.check_output([FP, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)]).strip())


def pick_music(identity, topic):
    sys.path.insert(0, r"F:\codex\矩阵制片\content")
    from music_rotation import reserve_music
    from store import DATA
    mem = sqlite3.connect(":memory:")
    src = sqlite3.connect((Path(DATA) / "content.sqlite3").resolve().as_uri() + "?mode=ro", uri=True)
    src.backup(mem); src.close()
    return reserve_music(mem, identity, topic=topic)


def char_times(srt):
    """[(char, start, end)] from a char-level srt; multi-char tokens are split evenly."""
    out = []
    for block in Path(srt).read_text(encoding="utf8", errors="ignore").strip().split("\n\n"):
        lines = block.strip().splitlines()
        if len(lines) < 3:
            continue
        a, b = lines[1].split(" --> ")
        t = lambda s: int(s[:2]) * 3600 + int(s[3:5]) * 60 + float(s[6:].replace(",", "."))
        s, e, text = t(a), t(b), "".join(lines[2:]).strip()
        text = "".join(c for c in text if c not in PUNCT and not c.isspace())
        for i, c in enumerate(text):
            out.append((c, s + (e - s) * i / len(text), s + (e - s) * (i + 1) / len(text)))
    return out


def phrases(text):
    """MixCut v2_video._subtitle_screens phrase split (without its styled_text fallback for >22-char clauses)."""
    out = []
    for clause in re.split(r"(?<=[，。！？；：、!?;])", text):
        if not clause:
            continue
        if out and len(out[-1]) + len(clause) <= 18 and out[-1][-1] not in "。！？!?":
            out[-1] += clause
        else:
            if len(clause) > 22:
                raise ValueError("单句超过 22 字，请在文案里加标点：" + clause)
            out.append(clause)
    return out


def main():
    p = argparse.ArgumentParser()
    for k in ("video", "narration", "script", "chars", "focus", "out", "request"):
        p.add_argument("--" + k, required=True)
    p.add_argument("--bgm")
    p.add_argument("--title-lines", nargs="+", required=True)
    a = p.parse_args()
    a.bgm = a.bgm or pick_music("comfyui_swap:" + Path(a.out).stem, "".join(a.title_lines))
    print("music", a.bgm)
    script = Path(a.script).read_text(encoding="utf-8-sig").strip()
    screens = phrases(script)
    spoken = [c for c in script if c not in PUNCT and not c.isspace()]
    times = char_times(a.chars)
    if not times:
        raise ValueError("字级时间为空")
    # line the script up with the recognised characters; characters whisper missed are interpolated between matches
    known = {}
    for m in difflib.SequenceMatcher(None, spoken, [c for c, _, _ in times], autojunk=False).get_matching_blocks():
        for k in range(m.size):
            known[m.a + k] = times[m.b + k]
    if len(known) < len(spoken) * .6:
        raise ValueError("识别结果和文案对不上，请检查 --chars")
    keys = sorted(known)

    def at(i):
        if i in known:
            return known[i]
        lo = [k for k in keys if k < i]
        hi = [k for k in keys if k > i]
        left = (lo[-1], known[lo[-1]][2]) if lo else (-1, 0.0)
        right = (hi[0], known[hi[0]][1]) if hi else (len(spoken), times[-1][2])
        step = (right[1] - left[1]) / (right[0] - left[0] - 1)
        start = left[1] + step * (i - left[0] - 1)
        return spoken[i], start, start + step
    total = math.ceil(duration(a.narration) * FPS - 1e-6)
    clip = duration(a.video)
    subs, idx = [], 0
    for k, text in enumerate(screens):
        n = sum(1 for c in text if c not in PUNCT and not c.isspace())
        first = subs[-1]["last"] if subs else 0
        end = at(idx + n - 1)[2] if k == len(screens) - 1 else at(idx + n)[1]
        last = math.ceil(end * FPS) if k == len(screens) - 1 else round(end * FPS)
        if last <= first:
            raise ValueError("字幕过短：" + text)
        subs.append({"text": text, "first": first, "last": last})
        idx += n
    sha = hashlib.sha256(Path(a.video).read_bytes()).hexdigest()
    shown = total / FPS
    req = {"version": 1, "title": "".join(a.title_lines), "title_lines": a.title_lines, "focus": a.focus,
           "output_file": str(Path(a.out).resolve()), "narration": str(Path(a.narration).resolve()),
           "bgm": str(Path(a.bgm).resolve()), "source_text": "".join(screens), "subtitles": subs,
           "shots": [{"file": str(Path(a.video).resolve()), "sha256": sha, "start": 0.0,
                      "end": round(min(clip, shown), 3), "first": 0, "last": total}]}
    Path(a.request).write_text(json.dumps(req, ensure_ascii=False, indent=2), encoding="utf8")
    for s in subs:
        print(f"{s['first'] / FPS:6.2f}-{s['last'] / FPS:6.2f}  {s['text']}")
    print("total frames", total, "clip seconds", clip)


if __name__ == "__main__":
    main()
