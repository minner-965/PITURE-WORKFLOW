"""Display-only punctuation policy for factory spoken captions."""
import re
import unicodedata

_NUMBER = r"[0-9０-９]+(?:[.．][0-9０-９]+)?[%％]?"
_RANGE = re.compile(rf"{_NUMBER}\s*[-－‐‑–—~～]\s*{_NUMBER}")
_NAME = re.compile(r"(?<!\w)[^\W_]+(?:[-－‐‑][^\W_]+)+(?!\w)")

def display_captions(parts):
    """Format already-timed raw screens together without moving their boundaries."""
    parts = [str(part or '') for part in parts]
    text = ''.join(parts)
    protected = set()
    for pattern in (_RANGE, _NAME):
        for match in pattern.finditer(text):
            protected.update(range(match.start(), match.end()))
    output = []
    offset = 0
    for part in parts:
        result = []
        for j, char in enumerate(part):
            i = offset + j
            previous = text[i - 1] if i else ''
            following = text[i + 1] if i + 1 < len(text) else ''
            numeric = char in '.．' and previous.isdigit() and following.isdigit()
            percent = char in '%％' and previous.isdigit()
            if i in protected or numeric or percent:
                result.append(char)
            elif unicodedata.category(char).startswith('P') or char in '~～':
                result.append(' ')
            else:
                result.append(char)
        output.append(' '.join(''.join(result).split()))
        offset += len(part)
    return output

def display_caption(text):
    return display_captions([text])[0]


def format_srt(subtitles, fps=25):
    def timestamp(frame):
        ms = round(frame * 1000 / fps)
        h, ms = divmod(ms, 3600000)
        m, ms = divmod(ms, 60000)
        sec, ms = divmod(ms, 1000)
        return f'{h:02}:{m:02}:{sec:02},{ms:03}'
    texts = display_captions([r.get('text', '') for r in subtitles])
    rows = [(r, text) for r, text in zip(subtitles, texts) if text]
    return ''.join(f"{i}\n{timestamp(row['first'])} --> {timestamp(row['last'])}\n{text}\n\n"
                   for i, (row, text) in enumerate(rows, 1))
