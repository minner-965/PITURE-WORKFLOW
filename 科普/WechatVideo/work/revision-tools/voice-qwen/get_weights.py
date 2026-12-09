from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from urllib.request import Request, urlopen
import os
import time

base = Path(__file__).resolve().parent
name = 'qwen3-tts-12hz-1.7b-customvoice-q8_0.gguf'
size = 2817055200
expected = 'c8ac3f94b6e73f137c0e7ecc9270bc8faec7a476ff799b87e48844d1d0987ac3'
baseurl = 'https://huggingface.co/audio-cpp/audio.cpp-gguf/resolve/main/Qwen3-TTS-12Hz-1.7B-CustomVoice-GGUF/' + name
piece = 16 * 1024 * 1024
folder = base / 'weights-cache'
folder.mkdir(exist_ok=True)

def fetch(i):
    start = i * piece
    end = min(start + piece, size) - 1
    path = folder / f'{i:04d}.bin'
    if path.exists() and path.stat().st_size == end - start + 1:
        return path
    for attempt in range(4):
        try:
            request = Request(f'{baseurl}?download=true&chunk={i}&retry={attempt}', headers={'Range': f'bytes={start}-{end}'})
            with urlopen(request, timeout=60) as response:
                assert response.status == 206 and response.getheader('Content-Range') == f'bytes {start}-{end}/{size}'
                data = response.read(end - start + 2)
            assert len(data) == end - start + 1
            path.write_bytes(data)
            return path
        except Exception as exc:
            if attempt == 3:
                raise
            print('retry', i, type(exc).__name__, flush=True)
            time.sleep(1 + attempt)

target = base / name
if not target.exists():
    count = (size + piece - 1) // piece
    with ThreadPoolExecutor(max_workers=7) as pool:
        for i, _ in enumerate(pool.map(fetch, range(count)), start=1):
            if i % 10 == 0:
                print(i, '/', count, flush=True)
    staged = base / (name + '.assembled')
    h = sha256()
    with staged.open('wb') as output:
        for i in range(count):
            data = (folder / f'{i:04d}.bin').read_bytes()
            h.update(data)
            output.write(data)
    assert h.hexdigest() == expected
    os.replace(staged, target)
    for i in range(count):
        (folder / f'{i:04d}.bin').unlink()
    print('SHA256 verified', h.hexdigest(), flush=True)
