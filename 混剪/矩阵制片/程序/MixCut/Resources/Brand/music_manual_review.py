"""Apply the user's SHA-bound manual listening decisions."""
from runtime_paths import path as runtime_path
import json, os
from pathlib import Path
def apply_manual_review(row):
    path=Path(os.environ.get('MIXCUT_MUSIC_MANUAL_REVIEW',str(Path(__file__).with_name('music_manual_review.json'))))
    try: entries=json.loads(path.read_text(encoding='utf-8-sig')).get('tracks',[])
    except (OSError, ValueError): return row
    match=next((x for x in entries if x.get('sha256')==row.get('sha256') and x.get('人工结论')=='无唱歌'),None)
    if match:
        if match.get('file'):
            match={**match,'file':str(runtime_path('bgm')/Path(match['file']).name)}
        row=dict(row); row.update(status='全曲复核未确认唱歌',reason='用户试听分离片段后确认无唱歌；按原曲 SHA-256 对应',manual_review=match)
    return row
