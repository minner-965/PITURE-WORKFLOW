"""Load the single shared caption policy from the active workspace or package."""
import os
import sys
from pathlib import Path

try:
    from caption_display import display_caption, display_captions, format_srt
except ModuleNotFoundError:
    explicit = os.environ.get('MIXCUT_MATRIX_WORKSPACE')
    bases = ([Path(explicit)] if explicit else []) + list(Path(__file__).resolve().parents)
    candidates = [candidate for base in bases for candidate in (base, base / 'content', base / '矩阵制片' / 'content')]
    folder = next((p for p in candidates if (p / 'caption_display.py').is_file()), None)
    if folder is None:
        raise RuntimeError('Shared factory caption policy is unavailable')
    sys.path.insert(0, str(folder))
    from caption_display import display_caption, display_captions, format_srt
