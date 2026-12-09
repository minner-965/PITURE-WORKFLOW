import json
import os
import subprocess
import sys
import tempfile
from urllib.parse import urlparse
from pathlib import Path

from brief import FILMS, ROOT, plain
from factory_locations import BUNDLE


def take(code, index, text, name=None, seed=6432, *, folder=None, speaker=None, spoken_text=None, studio_url=None, pronunciation_aliases=None):
    folder = folder if folder is not None else ROOT / code
    if speaker is None:
        sys.path.insert(0, str(Path('F:/codex/矩阵制片/content')))
        from store import configured_voices
        speaker = dict(name=configured_voices()[0], engine='cosyvoice-cli')
    engine = speaker.get('engine')
    prompt = spoken_text or text
    reading = text
    if pronunciation_aliases:
        from pypinyin import Style, lazy_pinyin
        for original, alias in pronunciation_aliases.items():
            if original not in text or lazy_pinyin(original, style=Style.TONE3) != lazy_pinyin(alias, style=Style.TONE3):
                raise ValueError(f'补录提示的声母、韵母和声调须与原稿一致 {original}/{alias}')
            reading = reading.replace(original, alias)
    if ''.join(c for c in prompt if c.isalnum()) != ''.join(c for c in reading if c.isalnum()):
        raise ValueError('A pickup can change punctuation and configured homophones only.')
    from contextlib import ExitStack
    import hashlib, shutil
    sys.path.insert(0, str(Path('F:/codex/矩阵制片/content')))
    from render import Speech
    voice = speaker.get('name')
    from store import configured_voices
    if voice not in configured_voices():
        raise ValueError('音色未在 MixCut 设置中启用')
    folder.mkdir(parents=True, exist_ok=True)
    stem = name or f'p{index}'
    wav, metadata = folder / f'{stem}.wav', folder / f'{stem}.source.json'
    with ExitStack() as stack:
        speech = Speech(stack)
        identity = speech.voice_identity(voice)
        if wav.is_file() and metadata.is_file():
            saved = json.loads(metadata.read_text('utf8'))
            if (saved.get('identity') == identity and saved.get('text') == text
                    and saved.get('spoken_text') == prompt and saved.get('seed') == seed
                    and saved.get('sha256') == hashlib.sha256(wav.read_bytes()).hexdigest()):
                return
        source = speech.record(voice, prompt, seed=seed)
        shutil.copy2(source, wav)
    metadata.write_text(json.dumps(dict(text=text, spoken_text=prompt, profile=identity['voice_sha256'],
        name=voice, studio='cosyvoice-cli', engine=identity['engine'], identity=identity, seed=seed,
        sha256=hashlib.sha256(wav.read_bytes()).hexdigest()), ensure_ascii=False, indent=2), 'utf8')

if __name__ == '__main__':
    for code in (sys.argv[1:] or FILMS):
        for i, block in enumerate(FILMS[code]['blocks']):
            take(code, i, ''.join(map(plain, block)), seed=6432+i)
