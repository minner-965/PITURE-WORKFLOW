"""Register reviewed in-house factory footage with verified source intervals."""
from runtime_paths import path as runtime_path
import json
import math
import subprocess
from pathlib import Path

from factory_replenish import _registration_lock
from matching import excluded_factory_media, excluded_factory_shot
from store import DATA, atomic, sha

OWNED_ROOT = Path(str(runtime_path('media_library') / '万物荟工厂'))
FFPROBE = Path(str(runtime_path('ffprobe')))


def register_owned(review_file):
    review = json.loads(Path(review_file).read_text('utf-8-sig'))
    records = review.get('owned_reviewed_scenes')
    if not isinstance(records, list) or not records:
        raise ValueError('缺少本厂逐镜核实清单')
    root = OWNED_ROOT.resolve(strict=True)
    verified = []
    for row in records:
        file = Path(row['file']).resolve(strict=True)
        if not file.is_file() or not file.is_relative_to(root):
            raise ValueError('只能登记本厂活动素材根内的实体文件')
        digest = sha(file)
        if digest != str(row['sha256']).lower() or excluded_factory_media(file, digest):
            raise ValueError('本厂原片 SHA 不符或已排除')
        start, end = float(row['start']), float(row['end'])
        if not math.isfinite(start) or not math.isfinite(end) or start < 0 or end - start < .5 or excluded_factory_shot(digest, start, end):
            raise ValueError('原片时间范围无效或已排除')
        proc = subprocess.run([str(FFPROBE), '-v', 'error', '-show_entries', 'format=duration:stream=codec_type', '-of', 'json', str(file)],
                              capture_output=True, text=True, encoding='utf8', errors='strict', timeout=30, check=True)
        probe = json.loads(proc.stdout)
        duration = float(probe['format']['duration'])
        if not any(s.get('codec_type') == 'video' for s in probe.get('streams', [])) or end > duration + .001:
            raise ValueError('原片无视频流或核实区间超出时长')
        description = str(row.get('description') or '').strip()
        basis = str(row.get('review_basis') or '').strip()
        if not description or not basis:
            raise ValueError('缺少可追溯的画面说明或核查依据')
        verified.append({'file':str(file), 'sha256':digest, 'start':start, 'end':end,
                         'description':description, 'category':'自有食品工厂生产实拍', 'reviewed':True,
                         'review_basis':basis, 'group':'万物荟工厂', 'original_sha256':digest, 'original_offset':0.0})
    target = DATA / '食品生产素材内容核查.json'
    added = 0
    with _registration_lock():
        inventory = json.loads(target.read_text('utf-8-sig')) if target.exists() else {'version':1, 'items':[]}
        for item in verified:
            current = [x for x in inventory['items'] if x.get('sha256') == item['sha256']]
            if current:
                if not any(x.get('file') == item['file'] and float(x.get('start',-1)) == item['start'] and float(x.get('end',-1)) == item['end'] and (x.get('original_sha256') or x.get('sha256')) == item['sha256'] and float(x.get('original_offset') or 0) == 0 for x in current):
                    raise ValueError('已登记的同 SHA 原片区间或父源不同，请先核查')
            else:
                inventory['items'].append(item); added += 1
        atomic(target, json.dumps(inventory, ensure_ascii=False, indent=2))
    return {'registered':len(verified), 'added':added, 'items':verified, 'index':str(target)}
