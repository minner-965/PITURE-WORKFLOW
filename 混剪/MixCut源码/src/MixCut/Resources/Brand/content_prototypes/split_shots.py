"""Split downloaded reference videos into per-shot clips for reuse/reference.
usage: split_shots.py DEST_ROOT GROUP REF_ID [REF_ID ...]
Writes DEST_ROOT/GROUP/<author>_<item_id>/shot_NN_<start>-<end>.mp4 (video only) + 来源.json + 镜头表.jpg"""
import json, os, re, sqlite3, subprocess, sys
from pathlib import Path
from contact_sheet import make_contact_sheet

sys.stdout.reconfigure(encoding="utf-8")
WORKSPACE = Path(os.environ.get('MIXCUT_MATRIX_WORKSPACE') or __import__('runtime_paths').path('workspace'))
FF = str(Path(os.environ.get('MIXCUT_CONTENT_BIN', WORKSPACE / 'WHFactory/project/work/mixcut-windows-main/publish/bin')) / 'ffmpeg.exe')
DATA = Path(os.environ.get('MIXCUT_CONTENT_DATA', WORKSPACE / '矩阵制片/内容生产数据'))
MIN_SHOT = 0.8
recover = '--recover-existing' in sys.argv[1:]
args = [x for x in sys.argv[1:] if x != '--recover-existing']
dest, group, ids = Path(args[0]), args[1], args[2:]
db = sqlite3.connect(DATA / "content.sqlite3")


def crop_of(video):
    """Letterboxed uploads (picture in a band between black bars) hide scene changes; detect the band."""
    r = subprocess.run([FF, "-hide_banner", "-i", str(video), "-vf", "fps=2,cropdetect=limit=24:round=2:reset=0", "-an", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    found = re.findall(r"crop=(\d+):(\d+):(\d+):(\d+)", r.stderr)
    if not found:
        return None
    w, h, x, y = map(int, found[-1])
    probe = re.search(r"Video:.*?(\d{3,4})x(\d{3,4})", r.stderr)
    if probe and h < int(probe.group(2)) * 0.85:
        return f"crop={w}:{h}:{x}:{y}"
    return None


CROP = None


def dissolve_cuts(video, fps=5, gap=3):
    """Cross-fades defeat ffmpeg's frame-to-frame scene score. Compare frames 1 s apart on a small
    grayscale copy and take the midpoint of each high-difference run as the cut."""
    import numpy as np
    W, H = 48, 86
    raw = subprocess.run([FF, "-v", "error", "-i", str(video), "-vf", f"fps={fps},scale={W}:{H},format=gray",
                          "-f", "rawvideo", "-"], capture_output=True).stdout
    f = np.frombuffer(raw, np.uint8).reshape(-1, H, W).astype(np.float32)
    if len(f) <= gap:
        return []
    d = np.abs(f[gap:] - f[:-gap]).mean(axis=(1, 2))
    thr = max(12.0, float(np.median(d)) * 1.6)
    cuts, run = [], []
    for i, v in enumerate(d):
        if v > thr:
            run.append(i)
        elif run:
            cuts.append((run[0] + run[-1]) / 2 / fps + gap / fps / 2); run = []
    if run:
        cuts.append((run[0] + run[-1]) / 2 / fps + gap / fps / 2)
    return cuts


def cuts(video, dur):
    global CROP
    CROP = crop_of(video)
    vf = (CROP + "," if CROP else "") + "select='gt(scene,0.18)',showinfo"
    r = subprocess.run([FF, "-hide_banner", "-i", str(video), "-vf", vf, "-an", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    ts = sorted(float(m) for m in re.findall(r"pts_time:([\d.]+)", r.stderr))
    if len(ts) < dur / 6:
        ts = sorted(set(ts) | set(dissolve_cuts(video)))
    bounds = [0.0]
    for t in ts:
        if t - bounds[-1] >= MIN_SHOT:
            bounds.append(t)
    if dur - bounds[-1] < MIN_SHOT and len(bounds) > 1:
        bounds.pop()
    return list(zip(bounds, bounds[1:] + [dur]))


for rid in ids:
    row = db.execute("select id,data from refs where id like ?", (rid + "%",)).fetchone()
    if not row:
        print("no ref", rid); continue
    full, d = row[0], json.loads(row[1]); meta = d.get("meta", {})
    source = WORKSPACE / '矩阵制片/content'
    if not (source / 'matching.py').is_file(): source = Path(__file__).resolve().parent.parent
    sys.path.insert(0, str(source))
    from matching import EXCLUDED_REFERENCE_IDS, excluded_factory_media, excluded_factory_shot, excluded_factory_intervals
    if (full in EXCLUDED_REFERENCE_IDS or str(meta.get("item_id", "")) in EXCLUDED_REFERENCE_IDS
            or excluded_factory_media("", source_title=str(meta.get("title", "")))):
        print("该参考为非食品生产素材，不拆入工厂选镜库", full); continue
    video = DATA / "benchmark_inbox" / f"{full}.mp4"
    author = re.sub(r'[\\/:*?"<>|\s]+', "", meta.get("author") or "未知")[:20]
    folder = dest / group / f"{author}_{meta.get('item_id', full[:12])}"
    folder.mkdir(parents=True, exist_ok=True)
    shots = cuts(video, d["duration"])
    excluded_intervals = excluded_factory_intervals(meta.get("item_id")) or excluded_factory_intervals(full)
    if excluded_intervals:
        # Preserve clean portions around the two medical inserts, using the
        # verified original timeline and never including a forbidden frame.
        safe = []
        for a, b in shots:
            pieces = [(a, b)]
            for x, y in excluded_intervals:
                pieces = [(u, v) for left, right in pieces
                          for u, v in ((left, min(right, x)), (max(left, y), right))
                          if v - u >= MIN_SHOT]
            safe.extend(pieces)
        shots = safe
    made = []
    for n, (a, b) in enumerate(shots, 1):
        out = folder / f"shot_{n:02d}_{a:05.1f}-{b:05.1f}.mp4"
        if not out.exists() and recover:
            continue  # explicitly removed or not yet encoded: never recreate it
        if not out.exists():
            subprocess.run([FF, "-v", "error", "-y", "-ss", f"{a:.3f}", "-i", str(video), "-t", f"{b - a:.3f}",
                            *(["-vf", CROP] if CROP else []), "-an", "-c:v", "libx264", "-crf", "18", "-preset", "fast", "-pix_fmt", "yuv420p", str(out)],
                           check=True)
        made.append({"file": out.name, "start": round(a, 2), "end": round(b, 2)})
    src = {"来源": meta.get("platform") or "抖音", "作品ID": meta.get("item_id"), "作者": meta.get("author"), "标题": meta.get("title"),
           "链接": meta.get("source_url"), "点赞": meta.get("likes"), "评论": meta.get("comments"),
           "对标库ID": full, "原片": str(video), "镜头": made}
    (folder / "来源.json").write_text(json.dumps(src, ensure_ascii=False, indent=1), "utf-8")
    make_contact_sheet(folder, made, FF)
    print(folder.name, len(made), "shots")



