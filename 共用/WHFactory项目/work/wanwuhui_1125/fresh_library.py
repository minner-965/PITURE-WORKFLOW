"""Refresh this project's footage and music index from its two configured media roots."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

from brief import ROOT
from media_index import probe

INDEX = ROOT / '素材库索引.json'
VIDEO = {'.mp4', '.mov', '.mkv', '.m4v', '.avi', '.webm', '.mxf', '.mts', '.m2ts', '.wmv'}
AUDIO = {'.m4a', '.aac', '.mp3', '.wav', '.flac', '.ogg', '.aif', '.aiff', '.wma', '.opus'}
IMAGE = {'.jpg', '.jpeg', '.png', '.webp', '.tif', '.tiff', '.bmp', '.heic', '.avif'}


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile('w', dir=path.parent, encoding='utf8', delete=False) as out:
        temp = Path(out.name)
        try:
            json.dump(data, out, ensure_ascii=False, indent=2)
            out.write('\n')
        except BaseException:
            out.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def inspect(item, cache):
    root_id, root, path = item
    full = str(path)
    try:
        before = path.stat()
        stamp = [before.st_size, before.st_mtime_ns, before.st_ctime_ns]
        previous = cache.get(full)
        if previous and stamp == previous['stamp']:
            return dict(previous, root=root_id, relative=path.relative_to(root).as_posix()), None
        data = probe(path)
        streams = data.get('streams', [])
        video = next((s for s in streams if s['codec_type']=='video' and not s.get('disposition',{}).get('attached_pic')), {})
        audio = next((s for s in streams if s['codec_type']=='audio'), {})
        kind = 'image' if path.suffix.lower() in IMAGE else 'video' if video else 'audio'
        if not video and not audio:
            return None, {'path':full, 'reason':'无可识别的媒体流'}
        with path.open('rb') as src:
            digest = hashlib.file_digest(src,'sha256').hexdigest()
        after = path.stat()
        if [after.st_size,after.st_mtime_ns,after.st_ctime_ns] != stamp:
            return None, {'path':full, 'reason':'扫描时文件发生变化'}
        rotation = next((float(s['rotation']) for s in video.get('side_data_list',[]) if 'rotation' in s), 0)
        w, h = int(video.get('width',0)), int(video.get('height',0))
        if abs(round(rotation)) % 180 == 90: w,h = h,w
        return dict(root=root_id, relative=path.relative_to(root).as_posix(), path=full, kind=kind,
                    sha256=digest, stamp=stamp, width=w, height=h, duration=float(data.get('format',{}).get('duration') or 0),
                    fps=video.get('avg_frame_rate'), transfer=video.get('color_transfer',''),
                    space=video.get('color_space',''), color_range=video.get('color_range','')), None
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        return None, {'path':full, 'reason':str(error)}


def refresh(roots):
    roots = [Path(r).resolve(strict=True) for r in roots]
    for r in roots:
        if not r.is_dir():
            raise NotADirectoryError(r)
    existing = json.loads(INDEX.read_text('utf8')) if INDEX.is_file() else {}
    cache = {entry['path']:entry for entry in existing.get('media',[])}
    files = [(i, root, f) for i,root in enumerate(roots) for f in sorted(root.rglob('*'))
             if f.suffix.lower() in VIDEO|AUDIO|IMAGE and f.is_file()]
    with ThreadPoolExecutor(max_workers=3) as pool:
        checked = list(pool.map(lambda item:inspect(item,cache), files))
    media = [m for m,e in checked if m is not None]
    issues = [e for m,e in checked if e is not None]
    groups = {m['sha256']:m['kind'] for m in media}
    result = dict(scanned_at=datetime.now().astimezone().isoformat(timespec='seconds'),
                  roots=[str(r) for r in roots], counts=dict(Counter(m['kind'] for m in media)),
                  unique_counts=dict(Counter(groups.values())), issues=issues, media=media)
    write_json(INDEX, result)
    print('Library refreshed:', result['counts'], 'unique', result['unique_counts'], 'unreadable',len(issues), flush=True)
    return result


if __name__ == '__main__':
    rules = json.loads((ROOT/'制作规则.json').read_text('utf8'))
    refresh(rules['media_roots'])
