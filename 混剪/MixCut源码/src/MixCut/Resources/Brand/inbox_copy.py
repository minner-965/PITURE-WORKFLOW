"""Resolve the approved copy for one finished file before unattended publication."""
from runtime_paths import path as runtime_path
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import publish_text
from store import BIN, atomic, connect, settings


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def article_script(video):
    for candidate in (video.with_suffix('.口播稿.md'), video.with_suffix('.srt')):
        if not candidate.is_file():
            continue
        text = candidate.read_text('utf-8-sig')
        if candidate.suffix == '.srt':
            text = '\n'.join(s for s in text.splitlines() if s.strip() and not s.strip().isdigit() and '-->' not in s)
        return text
    from voice_timeline import sense_timestamps
    with tempfile.TemporaryDirectory(prefix='mixcut-inbox-audio-') as folder:
        wav = Path(folder) / 'speech.wav'
        subprocess.run([str(runtime_path('ffmpeg')), '-nostdin', '-v', 'error', '-y', '-i', str(video), '-vn',
                        '-ac', '1', '-ar', '16000', '-c:a', 'pcm_s16le', str(wav)], check=True, capture_output=True, timeout=180)
        result = sense_timestamps(wav)
    if not result or not result.get('tokens'):
        raise ValueError('科普片没有可识别的口播；可在同一目录放入与片名对应的 .口播稿.md 或 .srt')
    tokens, times = result['tokens'], result['timestamps']
    lines = []
    sentence = ''
    for index, token in enumerate(tokens):
        if sentence and index and times[index]-times[index-1] >= .48:
            lines.append(sentence); sentence = ''
        sentence += token
    return '\n'.join([*lines, sentence]).strip()


def require_active_approval(db, approval_id):
    task_table = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='script_pipeline_tasks'").fetchone()
    if task_table:
        task = db.execute("SELECT status,ref_id,variant_id FROM script_pipeline_tasks WHERE approval_id=?", (approval_id,)).fetchone()
        if task:
            if task[0] in ('已取消','已放弃'):
                raise ValueError('该稿的自动制片任务已取消或放弃')
            from script_pipeline import require_not_abandoned
            require_not_abandoned(db,task[1],task[2])


def current_copy(copy, source_hash, cfg, check_only):
    if not isinstance(copy, dict):
        if check_only:
            raise ValueError('发布资料尚未生成或待处理')
        return None
    if copy.get('origin') == publish_text.MANUAL or copy.get('policy') == publish_text.POLICY:
        return publish_text.validate(copy, cfg, source_hash)
    if not publish_text.should_refresh(copy):
        raise ValueError('发布资料来源或指纹无法确认，请人工核对，原文字已保留')
    if check_only:
        raise ValueError('旧发布资料已停用，等待按完整口播重新生成')
    return None


def generate_copy(path, data, source_hash, generator, *args):
    pending = data.get('pending_copy') or {}
    if pending.get('source_script_hash') == source_hash and pending.get('policy') == publish_text.POLICY:
        raise ValueError(pending['error'])
    try:
        return publish_text.unattended(generator, *args)
    except ValueError as error:
        if not str(error).startswith('发布资料待处理'):
            raise
        data['pending_copy'] = dict(policy=publish_text.POLICY, source_script_hash=source_hash, error=str(error))
        atomic(path, json.dumps(data, ensure_ascii=False, indent=2))
        raise


def prepare(db, video, expected_sha, channel, check_only=False):
    path = video.with_name(video.name+'.publish.json')
    cfg = settings(db)
    data = json.loads(path.read_text('utf-8-sig')) if path.is_file() else None
    if data is not None:
        if data.get('schema') != 1 or data.get('channel') != channel or data.get('video_sha256') != expected_sha:
            raise ValueError('发布资料与成片类型或视频指纹不一致')
    elif channel == 'article' and not check_only:
        data = dict(schema=1, channel=channel, source_id=video.stem, approval_id=None,
                    video_sha256=expected_sha, publish_text=None)
    else:
        raise ValueError('尚未取得与此片对应的审稿和交付资料')

    saved = data.get('publish_text')
    if channel == 'factory':
        import v2_batches
        parts = data.get('source_id', '').split(':')
        if len(parts) != 3 or parts[0] != 'content' or not parts[2].isdigit():
            raise ValueError('找不到工厂成片的正式审批批次')
        batch = v2_batches.load_batch(db, parts[1])
        item = batch['items'][int(parts[2])]
        _, variant, decision = v2_batches.approved(db, item, cfg)
        require_active_approval(db, decision['id'])
        film = item.get('film') or {}
        from render import require_current_voice
        from store import require_enabled_voice
        require_enabled_voice(db, film.get('voice'))
        require_current_voice(film)
        if decision['id'] != data.get('approval_id') or expected_sha != film.get('sha256') or not v2_batches.current_film_qc(film):
            raise ValueError('工厂混剪的审批或最终成片质检证明不匹配')
        source_hash = v2_batches.script_hash(variant)
        edited = variant.get('publish_text') or {}
        if edited.get('origin') == publish_text.MANUAL or (
                edited.get('policy') == publish_text.POLICY and (saved or {}).get('origin') != publish_text.MANUAL):
            saved = edited
        copy = current_copy(saved, source_hash, cfg, check_only)
        if not copy:
            pending = variant.get('publish_text_pending') or {}
            if pending.get('policy') == publish_text.POLICY and pending.get('source_script_hash') == source_hash:
                raise ValueError(pending['error'])
            copy = generate_copy(path, data, source_hash, publish_text.for_variant, variant, cfg)
    else:
        script = article_script(video)
        _, source_hash = publish_text.article_lines(script)
        copy = current_copy(saved, source_hash, cfg, check_only)
        if not copy:
            copy = generate_copy(path, data, source_hash, publish_text.from_article, script, cfg, data.get('approved_title'))

    if check_only:
        if (data.get('publish_text') or {}).get('sha256') != copy['sha256']:
            raise ValueError('稿件发布文字已修改，等待重新排期')
    elif data.get('publish_text') != copy:
        if digest(video) != expected_sha:
            raise ValueError('取得口播期间成片发生变化，等待下一次扫描')
        data.pop('pending_copy', None)
        data['publish_text'] = copy
        atomic(path, json.dumps(data, ensure_ascii=False, indent=2))
    return data


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('file', type=Path)
    parser.add_argument('sha')
    parser.add_argument('channel', choices=('factory', 'article'))
    parser.add_argument('--check-only', action='store_true')
    args = parser.parse_args()
    with connect() as db:
        result = prepare(db, args.file.resolve(), args.sha, args.channel, args.check_only)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except Exception as failure:
        print(str(failure), file=sys.stderr)
        sys.exit(1)
