"""Collect the verified, locally delivered chronological prefix of the four-account series."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import uuid


BATCH = Path(__file__).resolve().parent
STUDIO = BATCH.parents[1]
FACTORY = STUDIO.parent
TARGET = STUDIO / 'outputs/公众号系列/2025-2026/四个新公众号按发布时间'
OUTBOX = FACTORY / '矩阵成片/02-公众号科普'


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def sha256(path):
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def write_text_atomic(path, value):
    if path.exists() and path.read_text(encoding='utf-8-sig') == value:
        return
    temp = path.parent / ('.series-' + uuid.uuid4().hex + '.tmp')
    try:
        temp.write_text(value, encoding='utf-8')
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def install(source, target, expected, previous, *, link):
    if target.exists():
        current = sha256(target)
        if current == expected:
            return
        if current != previous:
            raise ValueError(f'同名文件已经修改，请核对 {target.name}')
    temp = target.parent / ('.series-' + uuid.uuid4().hex + '.tmp')
    try:
        if link:
            try:
                os.link(source, temp)
            except OSError:
                shutil.copyfile(source, temp)
        else:
            shutil.copyfile(source, temp)
        if sha256(temp) != expected:
            raise ValueError(f'复制期间内容发生变化 {source}')
        if target.exists():
            os.replace(temp, target)
        else:
            temp.rename(target)
    finally:
        temp.unlink(missing_ok=True)


def safe_name(text):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', ' ', text).strip(' .')


def collect():
    TARGET.mkdir(parents=True, exist_ok=True)
    manifest = TARGET / '成片顺序.json'
    previous = read_json(manifest)['films'] if manifest.exists() else []
    previous_by_id = {row['id']: row for row in previous}
    result = []
    playlist = ['#EXTM3U']
    ledger = (FACTORY / '矩阵制片/交付记录.sqlite3').as_uri() + '?mode=ro'
    with sqlite3.connect(ledger, uri=True, timeout=8) as db:
        for article in read_json(BATCH / 'queue.json')['articles']:
            if not article['in_range']:
                continue
            if (not article['coverage_confirmed'] or not article['body_available']
                    or article['date_precision'] != 'time' or article['order_basis'] != '时间'):
                break
            aid = article['id']
            if not re.fullmatch(r'four-[0-9a-f]{20}(?:-[0-9a-f]{10})?', aid):
                raise ValueError('文章标识格式未识别')
            number = len(result) + 1
            if number <= len(previous) and previous[number - 1]['id'] != aid:
                raise ValueError(f'已归档的第 {number} 篇顺序发生变化')
            key = f"单篇/{article['account']}/{aid}"
            row = db.execute('SELECT name,sha FROM films WHERE channel=? AND id=?',
                             ('article', key)).fetchone()
            if not row:
                break
            filename, film_sha = row
            if Path(filename).name != filename:
                raise ValueError('交付记录中的文件名不在成片目录内')
            for root in ('episodes', 'batch-projects'):
                episode = BATCH / root / aid
                if (episode / '修订中').exists():
                    continue
                if (episode / '验收.json').is_file() and (episode / '成片.mp4').is_file():
                    proof = read_json(episode / '验收.json')
                    if proof.get('filmSHA256') == film_sha:
                        break
            else:
                break
            video = OUTBOX / filename
            if not video.is_file():
                video = episode / '成片.mp4'
            subtitles = episode / '成片.srt'
            srt_sha = proof['srtSHA256']
            if sha256(video) != film_sha or sha256(subtitles) != srt_sha:
                raise ValueError(f'交付文件与工程核验记录不符 {aid}')
            title, account = article['title'], article['account']
            day = article['published_at'][:10]
            stem = f'{number:04} {day} {safe_name(account)} {safe_name(title)[:60]}'
            previous_row = previous_by_id.get(aid, {})
            name = previous_row.get('video', stem + '.mp4')
            caption = previous_row.get('subtitles', stem + '.srt')
            if Path(name).name != name or Path(caption).name != caption:
                raise ValueError('成片清单文件名不在目标目录内')
            install(video, TARGET / name, film_sha, previous_row.get('film_sha256'), link=True)
            install(subtitles, TARGET / caption, srt_sha, previous_row.get('srt_sha256'), link=False)
            result.append(dict(number=number, id=aid, account=account, title=title,
                               published_at=article['published_at'], video=name, subtitles=caption,
                               film_sha256=film_sha, srt_sha256=srt_sha, source=article['url']))
            playlist.extend([f"#EXTINF:{round(proof['duration'])},{account} · {title}", name])
    if len(result) < len(previous):
        raise ValueError('本次可核实的篇数少于上次归档，保留已有播放清单')
    write_text_atomic(manifest, json.dumps({'timezone': 'Asia/Shanghai', 'films': result},
                                          ensure_ascii=False, indent=2) + '\n')
    write_text_atomic(TARGET / '按顺序播放.m3u8', '\n'.join(playlist) + '\n')
    print(f'已归集 {len(result)} 篇连续成片至 {TARGET}')


if __name__ == '__main__':
    collect()
