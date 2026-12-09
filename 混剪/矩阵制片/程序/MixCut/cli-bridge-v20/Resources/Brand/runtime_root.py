"""Shared application runtime root; explicit test roots always take precedence."""
import os
from pathlib import Path

from runtime_paths import settings, path as runtime_path

def runtime_root():
    value=os.environ.get('MIXCUT_DATA_ROOT','').strip()
    if value: return Path(value).expanduser().resolve()
    if settings().get("data_root"): return runtime_path("data_root")
    for env in ('APPDATA','LOCALAPPDATA'):
        anchor=os.environ.get(env,'').strip()
        pointer=Path(anchor)/'MixCut'/'data-root.txt' if anchor else None
        if pointer and pointer.is_file():
            try:
                configured=pointer.read_text('utf-8-sig').strip()
                if configured and Path(configured).is_dir(): return Path(configured).resolve()
            except OSError: pass
    return (Path(os.environ.get('APPDATA') or os.environ.get('LOCALAPPDATA') or Path.home())/'MixCut').resolve()
