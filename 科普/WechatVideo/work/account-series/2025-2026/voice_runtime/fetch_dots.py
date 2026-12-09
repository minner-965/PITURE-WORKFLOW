"""Resume the VoiceStudio catalogue's pinned Windows-compatible Mandarin model."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from urllib.request import Request, urlopen
import os
import time

revision = 'dc6fecccc2b0c6bdda0a8b2f38fa61394fee0b9c'
name = 'dots-tts-soar-q8_0.gguf'
size = 2962749632
digest = '0633a6b4b705accee3858ffb129f403dc5aa64e634a80f713f4bde6f002fc2f0'
cache = Path(os.environ['LOCALAPPDATA']) / 'OmniVoice/hf_cache/models--audio-cpp--audio.cpp-gguf'
target = cache / 'snapshots' / revision / 'DotTTS-SOAR-GGUF' / name
parts = cache / 'downloads' / digest
url = f'https://huggingface.co/audio-cpp/audio.cpp-gguf/resolve/{revision}/DotTTS-SOAR-GGUF/{name}'
block = 8 * 1024**2

def fetch(i):
    first, last = i * block, min((i+1)*block, size)-1
    path = parts / f'{i:04d}.part'
    if path.is_file() and path.stat().st_size == last-first+1:
        return
    for attempt in range(6):
        try:
            req = Request(f'{url}?download=true&part={i}&attempt={attempt}',headers={'Range':f'bytes={first}-{last}'})
            with urlopen(req,timeout=80) as result:
                if result.status != 206 or result.headers.get('Content-Range') != f'bytes {first}-{last}/{size}':
                    raise IOError('The server did not return the requested model segment')
                data = result.read(last-first+2)
            if len(data) != last-first+1:
                raise EOFError('Incomplete model segment')
            tmp=path.with_suffix('.tmp')
            tmp.write_bytes(data)
            tmp.replace(path)
            return
        except OSError:
            if attempt == 5:
                raise
            time.sleep(attempt+1)

def run():
    if target.is_file() and target.stat().st_size==size:
        with target.open('rb') as fin:
            import hashlib
            if hashlib.file_digest(fin,'sha256').hexdigest()==digest:
                print('Verified',target,flush=True)
                return
    parts.mkdir(parents=True,exist_ok=True)
    target.parent.mkdir(parents=True,exist_ok=True)
    count=(size+block-1)//block
    with ThreadPoolExecutor(max_workers=8) as pool:
        for i,_ in enumerate(pool.map(fetch,range(count)),1):
            if not i%20:print(i,count,flush=True)
    h=sha256()
    temp=target.with_suffix('.pending')
    with temp.open('wb') as out:
        for i in range(count):
            data=(parts/f'{i:04d}.part').read_bytes()
            h.update(data)
            out.write(data)
    if h.hexdigest()!=digest:
        raise RuntimeError('The weight file differs from the official Hugging Face LFS digest.')
    os.replace(temp,target)
    for i in range(count):
        (parts/f'{i:04d}.part').unlink()
    print('Verified',target,flush=True)

if __name__=='__main__':
    run()
