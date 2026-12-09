"""Check footage and embedded illustrations for visible domains using local Windows OCR."""
import argparse
import asyncio
import hashlib
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unicodedata
import uuid


BATCH = Path(__file__).resolve().parents[1]
STUDIO = BATCH.parents[1]
ORDERED = STUDIO / 'outputs/公众号系列/2025-2026/四个新公众号按发布时间'
CHECKS = BATCH / '画面核查'
FFMPEG = STUDIO / 'work/hyperframes-tools/ffmpeg/bin/ffmpeg.exe'
sys.path.insert(0, str(STUDIO / 'work/account-series/2025-2026'))
from ocr_public import Language, OcrEngine, recognize
DOMAIN = re.compile(
    r'(?:https?\s*:\s*//|www\s*\.|(?<![A-Za-z0-9-])(?:[A-Za-z0-9][A-Za-z0-9-]*\.)+'
    r'(?:com|cn|net|org|gov|edu|io|co|biz|uk|us|de|fr|au|jp|kr|id|mx|br|eu|ca|hk|tw|sg|ai|'
    r'info|app|shop|store|site|online|tech|vip|xyz|top)(?![A-Za-z]))', re.I)
PROMPT = re.compile(r'扫码|掃碼|扫描二维码|掃描二維碼|访问网站|訪問網站')


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def write_atomic(path, data):
    temp = path.with_name('.' + uuid.uuid4().hex + '.json')
    try:
        temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


class ScreenText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hidden = 0
        self.lines = []

    def handle_starttag(self, tag, attrs):
        if tag in ('head', 'style', 'script'):
            self.hidden += 1

    def handle_endtag(self, tag):
        if tag in ('head', 'style', 'script'):
            self.hidden -= 1

    def handle_data(self, data):
        if not self.hidden and data.strip():
            self.lines.append(data)


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def sampled_frames(episode, duration, fps):
    timing = episode / 'timing.json'
    scenes = read(timing).get('scenes', []) if timing.is_file() else []
    if scenes:
        seconds = [start + (end - start) * fraction for scene in scenes
                   for start, end in [(float(scene['start']), float(scene['end']))]
                   for fraction in (.27, .73) if end > start]
    else:
        seconds = [duration * (index + .5) / 8 for index in range(8)]
    last = max(0, round(duration * fps) - 1)
    return sorted({min(last, max(0, round(t * fps))) for t in seconds})


def candidates(lines):
    matches = []
    for line in lines:
        text = unicodedata.normalize('NFKC', line)
        text = re.sub(r'\s*([.:/])\s*', r'\1', text)
        if DOMAIN.search(text) or PROMPT.search(text.replace(' ', '')):
            matches.append(line)
    return matches


async def read_frames(images):
    language = 'zh-Hans-CN'
    engine = OcrEngine.try_create_from_language(Language(language))
    if engine is None:
        raise RuntimeError('Windows 中文识字引擎不可用')
    frames = []
    for image in images:
        frames.append({'lines': await recognize(engine, image)})
    return {'language': language, 'frames': frames}


def check_codes_and_layout(row, video, episode):
    qr_path = CHECKS / (row['id'] + '-二维码.json')
    sha = row['film_sha256']
    if not qr_path.is_file() or read(qr_path).get('sha256') != sha:
        upstream = STUDIO / 'work/customs-work-20261130'
        env = dict(os.environ, PYTHONPATH=str(upstream / 'sources/qr-decoder'))
        result = qr_path.with_name(row['id'] + '-' + uuid.uuid4().hex + '.json')
        try:
            subprocess.run([sys.executable, '-B', '-X', 'utf8',
                            str(upstream / 'QA/scan_all_frames.py'), str(video), str(result)],
                           env=env, check=True, stdout=subprocess.DEVNULL)
            if read(result)['sha256'] != sha:
                raise ValueError('二维码检查与成片哈希不一致')
            os.replace(result, qr_path)
        finally:
            result.unlink(missing_ok=True)
    scan = read(qr_path)
    declared = scan.get('declared_frames')
    if not scan['decoded_frames'] or (declared not in (None, 'N/A') and int(declared) != scan['decoded_frames']):
        raise ValueError('二维码检查未覆盖全部可解码帧')
    subtitles = (ORDERED / row['subtitles']).read_text(encoding='utf-8-sig')
    if digest(ORDERED / row['subtitles']) != row['srt_sha256']:
        raise ValueError('字幕文件与成片顺序记录不一致')
    page = episode / 'film/index.html'
    visible = ScreenText()
    if page.is_file():
        visible.feed(page.read_text(encoding='utf8'))
    terms = {'sha256': sha, 'decoded_frames': scan['decoded_frames'],
             'qr_detections': len(scan['qr_hits']),
             'subtitle_links_or_scan_prompts': candidates(subtitles.splitlines()),
             'on_screen_layout_text_checked': page.is_file(),
             'layout_links_or_scan_prompts': candidates(visible.lines)}
    write_atomic(CHECKS / (row['id'] + '-字幕与版面网址.json'), terms)
    return terms


def verify(row):
    video = ORDERED / row['video']
    sha = row['film_sha256']
    if digest(video) != sha:
        raise ValueError('播放目录中的成片与记录不一致')
    report = CHECKS / (row['id'] + '-实帧网址.json')
    for subfolder in ('episodes', 'batch-projects'):
        episode = BATCH / subfolder / row['id']
        if (episode / '验收.json').is_file():
            proof = read(episode / '验收.json')
            if proof.get('filmSHA256') == sha:
                break
    else:
        raise ValueError('无法将播放文件与分镜时长核对')
    scan = check_codes_and_layout(row, video, episode)
    if report.is_file():
        old = read(report)
        if old.get('film_sha256') == sha and old.get('sampled_frames'):
            return old, scan
    fps = float(proof['fps'])
    numbers = sampled_frames(episode, float(proof['duration']), fps)
    with tempfile.TemporaryDirectory(prefix='read-frames-', dir=CHECKS) as work:
        scratch = Path(work)
        pattern = '+'.join(f'eq(n,{n})' for n in numbers)
        subprocess.run([str(FFMPEG), '-nostdin', '-v', 'error', '-i', str(video), '-an',
                        '-vf', f"select='{pattern}',scale=810:-2", '-fps_mode', 'vfr',
                        '-q:v', '2', str(scratch / '%03d.jpg')], check=True)
        images = sorted(scratch.glob('*.jpg'))
        if len(images) != len(numbers):
            raise ValueError('实际抽帧数与分镜采样不符')
        reading = asyncio.run(read_frames(images))
        if len(reading['frames']) != len(numbers):
            raise ValueError('实际识字帧数与抽帧数不符')
        details = []
        for number, frame in zip(numbers, reading['frames']):
            details.append({'frame': number, 'seconds': round(number / fps, 3),
                            'recognized_lines': frame['lines'],
                            'candidates': candidates(frame['lines'])})
    hits = [r for r in details if r['candidates']]
    result = {'film_sha256': sha, 'method': 'Windows OCR, each scene sampled at 27% and 73%',
              'language': reading['language'], 'sampled_frames': numbers,
              'candidates': hits, 'details': details}
    write_atomic(report, result)
    return result, scan


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--number', type=int, help='Only check this numbered film')
    args = parser.parse_args()
    CHECKS.mkdir(exist_ok=True)
    summary = []
    for row in read(ORDERED / '成片顺序.json')['films']:
        if args.number is None or row['number'] == args.number:
            observed, scan = verify(row)
            item = dict(number=row['number'], title=row['title'], id=row['id'],
                        sha256=row['film_sha256'], qr_frames=scan['decoded_frames'],
                        qr_detections=scan['qr_detections'],
                        ocr_frames=len(observed['sampled_frames']),
                        ocr_candidate_frames=len(observed['candidates']),
                        layout_checked=scan['on_screen_layout_text_checked'],
                        layout_candidates=len(scan['layout_links_or_scan_prompts']),
                        subtitle_candidates=len(scan['subtitle_links_or_scan_prompts']))
            summary.append(item)
            print(item['number'], item['qr_frames'], item['qr_detections'],
                  item['ocr_frames'], item['ocr_candidate_frames'], flush=True)
    if args.number is None:
        write_atomic(CHECKS / '顺序成片核查.json', summary)


if __name__ == '__main__':
    main()
