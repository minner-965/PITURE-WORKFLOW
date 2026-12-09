from runtime_paths import path as runtime_path
"""Shared narration, subtitle formatting and media-process helpers."""
import hashlib
import json
import errno
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import uuid
import time
from contextlib import contextmanager, nullcontext, ExitStack

from benchmarks import probe
from store import BIN, DATA, FACTORY, atomic, fingerprint


@contextmanager
def voice_cache_lock(cache, key):
    """Serialize a cache key across processes using one shared lock file."""
    lockfile = cache / '.voice-cache.lock'
    with lockfile.open('a+b') as stream:
        offset = int(key[:4], 16)
        stream.seek(offset)
        if os.name == 'nt':
            import msvcrt
            while True:
                try:
                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError as exc:
                    if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                        raise
                    time.sleep(.1)
        else:
            import fcntl
            fcntl.lockf(stream.fileno(), fcntl.LOCK_EX, 1, offset)
        try:
            yield
        finally:
            stream.seek(offset)
            if os.name == 'nt':
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.lockf(stream.fileno(), fcntl.LOCK_UN, 1, offset)


def valid_voice_cache(dst, voice, line, identity, seed=42):
    try:
        source = dst.with_suffix('.source.json')
        record = json.loads(source.read_text('utf-8-sig'))
        return (record.get('identity') == identity and record.get('voice') == voice
                and record.get('text') == line and record.get('seed', 42) == seed and dst.is_file()
                and record.get('sha256') == hashlib.sha256(dst.read_bytes()).hexdigest())
    except (OSError, ValueError, TypeError, AttributeError):
        return False


def run(args, cwd=None, env=None, timeout=1800):
    proc = subprocess.run(
        [str(s) for s in args],
        cwd=cwd,
        env=env,
        capture_output=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
        timeout=timeout,
    )
    if proc.returncode:
        raise ValueError(Path(args[0]).name + "：" + proc.stderr.decode("utf-8", "replace")[-1000:])


def voice_lines(text):
    clauses = re.findall(r"[^。！？，、；,;!?]+[。！？，、；,;!?]?", text)
    lines = []
    for phrase in clauses:
        if lines and len(lines[-1]) + len(phrase) <= 26 and lines[-1][-1] not in "。！？!?":
            lines[-1] += phrase
        else:
            lines.append(phrase)
    return lines or [text]


def load_voice_registry():
    return json.loads(runtime_path('voice_registry').read_text('utf-8-sig'))


_verified_voice_files = {}


def require_current_voice(film):
    """Reject unproved or stale factory narration without changing historical data."""
    voice = film.get('voice')
    if voice not in ('杨平', '真真'):
        raise ValueError('成片缺少有效工厂音色身份，需重做')
    with ExitStack() as stack:
        current = Speech(stack).voice_identity(voice)
    if film.get('voice_identity') != current:
        raise ValueError('成片音色版本与当前登记不一致或缺少身份，需重做')
    evidence_path = Path(film.get('voice_evidence') or '')
    if not evidence_path.is_file():
        raise ValueError('成片缺少逐句配音身份凭据，需重做')
    if not film.get('voice_evidence_sha256') or hashlib.sha256(evidence_path.read_bytes()).hexdigest() != film['voice_evidence_sha256']:
        raise ValueError('成片逐句配音凭据指纹不符，需重做')
    evidence = json.loads(evidence_path.read_text(encoding='utf-8-sig'))
    if evidence.get('voice') != voice or evidence.get('voice_identity') != current or not evidence.get('sentences'):
        raise ValueError('成片逐句配音凭据与当前登记不一致，需重做')
    return current


class Speech:
    def __init__(self, stack, profiles=None):
        self.stack = stack
        self.backend = None
        self._verified_files = _verified_voice_files
        self.profiles = profiles

    def voice_identity(self, voice):
        if voice not in ('杨平', '真真'):
            raise ValueError('未配置该工厂音色')
        spec = (self.profiles if self.profiles is not None else load_voice_registry()).get(voice)
        if not spec:
            raise ValueError('音色未登记：' + voice)
        identity = {key: value for key, value in spec.items() if key != 'calibration'}
        if (identity.get('engine') != 'cosyvoice-cli' or not isinstance(identity.get('version'), str)
                or not identity['version'].strip() or not isinstance(identity.get('tempo'), (int, float))
                or isinstance(identity.get('tempo'), bool) or not math.isfinite(identity['tempo'])
                or not .5 <= identity['tempo'] <= 2):
            raise ValueError('音色登记缺少新版文件、版本或有效语速，需更新后重做')
        if identity.get('engine') == 'cosyvoice-cli':
            voice_root = runtime_path('voice_root')
            for field, digest in [('voice_file', 'voice_sha256'), ('base_model', 'base_model_sha256')]:
                if not isinstance(identity.get(field), str) or not re.fullmatch(r'[0-9a-f]{64}', str(identity.get(digest, ''))):
                    raise ValueError('音色登记文件或 SHA 无效')
                path = (voice_root / identity[field]).resolve()
                if not path.is_relative_to(voice_root):
                    raise ValueError('音色登记文件不在设置指定的音色资源目录')
                if not path.is_file():
                    raise ValueError('音色文件缺失：' + str(path))
                before = path.stat()
                signature = (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns)
                cached = self._verified_files.get(str(path))
                if cached and cached[0] == signature and cached[1] == identity.get(digest):
                    actual = cached[1]
                else:
                    hasher = hashlib.sha256()
                    with path.open('rb') as stream:
                        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                            hasher.update(chunk)
                    after = path.stat()
                    if signature != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns):
                        raise ValueError('音色文件校验期间发生变化：' + str(path))
                    actual = hasher.hexdigest()
                    if actual != identity.get(digest):
                        raise ValueError('音色文件指纹不符：' + str(path))
                    self._verified_files[str(path)] = (signature, actual)
                identity[digest] = actual
        return identity

    def record(self, voice, line, *, fresh=False, seed=42):
        if voice not in ("真真", "杨平"):
            raise ValueError("未配置该工厂音色")
        if type(seed) is not int or not 0 <= seed <= 2**31 - 1:
            raise ValueError('配音 seed 必须是 0 至 2147483647 的整数')
        cache = DATA / "voice-cache"
        cache.mkdir(parents=True, exist_ok=True)
        identity = self.voice_identity(voice)
        key = ["cosyvoice-q8-v1", voice, line] if identity is None else ["cosyvoice-q8-v2", voice, identity, line]
        if seed != 42:
            key = [*key, 'seed', seed]
        if fresh:
            key = [*key, 'fresh', uuid.uuid4().hex]
        digest = fingerprint(key)
        dst = cache / (digest + ".wav")
        needs_source = identity is not None or seed != 42
        lock = voice_cache_lock(cache, digest) if needs_source and not fresh else nullcontext()
        with lock:
            if needs_source:
                if valid_voice_cache(dst, voice, line, identity, seed):
                    return dst
            elif dst.exists():
                return dst
            return self._record_to(cache, dst, voice, line, identity, fresh, seed)

    def _record_to(self, cache, dst, voice, line, identity, fresh, seed):
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            folder = Path(tmp)
            raw = folder / "speech.wav"
            voice_root = runtime_path('voice_root')
            run([runtime_path('cosyvoice_cli'), '--cpu', '--threads', '4',
                 '--model', voice_root / identity['base_model'], '--prompt-speech', voice_root / identity['voice_file'],
                 '--text', line, '--seed', str(seed), '--output', raw])
            final = folder / "voice.wav"
            speed = ["-af", f"atempo={identity['tempo']}"] if identity.get("tempo", 1) != 1 else []
            run(
                [
                    runtime_path('ffmpeg'),
                    "-v",
                    "error",
                    "-i",
                    raw,
                    *speed,
                    "-ar",
                    "24000",
                    "-ac",
                    "1",
                    "-c:a",
                    "pcm_s16le",
                    final,
                ]
            )
            if "audio" not in probe(final)[1]:
                raise ValueError("配音工具没有输出有效音频")
            os.replace(final, dst)
            metadata = {'voice': voice, 'text': line, 'identity': identity, 'fresh': fresh, 'seed': seed,
                        'sha256': hashlib.sha256(dst.read_bytes()).hexdigest()}
            atomic(dst.with_suffix('.source.json'), json.dumps(metadata, ensure_ascii=False, indent=2))
        return dst


def timestamp(t):
    n = round(100 * t)
    return f"{n // 360000}:{n // 6000 % 60:02}:{n // 100 % 60:02}.{n % 100:02}"


def styled_text(value, width):
    value = value.replace("\\", "＼").replace("{", "｛").replace("}", "｝")
    value = " ".join(value.split())
    lines = []
    while len(value) > width:
        # Prefer a phrase boundary near the visual midpoint; keep common product names together.
        target = min(width, max(1, round(len(value) / math.ceil(len(value) / width))))
        protected = set()
        for match in re.finditer(
            "软胶囊|硬胶囊|胶囊|保健食品|保健品|OEM|ODM|打样|配方|包装|样品|片剂|粉剂|标签|规格", value, re.I
        ):
            protected.update(range(match.start() + 1, match.end()))
        candidates = [
            i
            for i in range(max(1, target - 4), min(width, len(value) - 1) + 1)
            if i not in protected and value[i] not in "，。！？、的"
        ]

        def rank(i):
            boundary = (
                value[i - 1] in "，；、：！？"
                or any(value[i:].startswith(p) for p in ("怎么", "如何", "先看", "判断", "拿到"))
                or any(value[:i].endswith(p) for p in ("判断", "如何选", "怎么选", "要核对"))
            )
            return abs(i - target) - (3 if boundary else 0)

        split = min(candidates, key=rank) if candidates else width
        lines.append(value[:split])
        value = value[split:]
    return r"\N".join([*lines, value])


def validate_unique_source_ranges(shots):
    """Reject replayed source intervals within one film, including aliases with provenance."""
    seen = {}
    for shot in shots:
        source = str(shot.get('source_sha') or shot.get('sha') or '').lower()
        if not source:
            raise ValueError('镜头缺少来源指纹，无法核验重播')
        offset = float(shot.get('source_offset', 0))
        start = float(shot['start']) + offset
        duration = float(shot.get('source_duration', shot['length']))
        if duration <= 0:
            raise ValueError('镜头源时间无效')
        end = start + duration
        for prior_start, prior_end in seen.get(source, []):
            if min(end, prior_end) - max(start, prior_start) > .02:
                raise ValueError(f'同片素材源时间重复：{source[:12]} {start:.2f}–{end:.2f} 秒；请重新选镜')
        seen.setdefault(source, []).append((start, end))
