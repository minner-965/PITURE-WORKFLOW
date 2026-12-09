"""Inventory the exact source-machine dependencies before building a migration archive."""
import json
import os
import sqlite3
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOME = Path.home()
LOCAL = Path(os.environ['LOCALAPPDATA'])
ROAM = Path(os.environ['APPDATA'])
SOURCE = HOME/'Documents/Codex/2026-11-24'
H = SOURCE/'h/work'
DEPENDENCIES = HOME/'.cache/codex-runtimes/codex-primary-runtime/dependencies'


def main():
    db = ROAM/'MixCut/mixcut.db'
    snapshot = HERE/'mixcut-store.sqlite'
    with sqlite3.connect(db.as_uri()+'?mode=ro', uri=True) as source, sqlite3.connect(snapshot) as target:
        source.backup(target)
        if target.execute('pragma integrity_check').fetchone()[0]!='ok':
            raise ValueError('MixCut 数据库快照校验失败')
    local_settings = json.loads((ROAM/'MixCut/settings.json').read_text('utf-8-sig'))
    permitted = {'last_nav_item','window_maximized','window_width','window_height','last_export_resolution',
                 'has_completed_onboarding','last_export_codec','last_export_quality',
                 'did_ensure_custom_group_strategy_v1','did_backfill_segment_frames_v1',
                 'did_regenerate_segment_thumbnails_to_first_frame_v1'}
    (HERE/'mixcut-settings.json').write_text(json.dumps({k:v for k,v in local_settings.items() if k in permitted},
        ensure_ascii=False,indent=2),'utf8')
    items = [
        (DEPENDENCIES/'python', 'python'),
        (DEPENDENCIES/'native/powershell', 'pwsh'),
        (LOCAL/'Programs/MixCut', 'MixCut'),
        (LOCAL/'MixCut/whisper-models', 'mixcut-store/whisper-models'),
        (LOCAL/'MixCut/demucs-models', 'mixcut-store/demucs-models'),
        (snapshot, 'mixcut-store/mixcut.db'),
        (HERE/'mixcut-settings.json', 'mixcut-store/settings.json'),
        (SOURCE/'https-pcp-kuaizi-co-creative-v5share/work/copy-1125/scripts.json', 'history/scripts.json')
    ]
    for name in ('Videos','Thumbnails','Dubs','BGM','Stems'):
        if (ROAM/'MixCut'/name).is_dir():
            items.append((ROAM/'MixCut'/name,f'mixcut-store/{name}'))
    for name in ['account-series/chronicle/check_speech.py', 'account-series/chronicle/arrange.py',
                 'account-series/2025-2026/素材索引/library.json', 'revision-tools/pylib',
                 'revision-tools/instruments','revision-tools/kokoro-int8-multi-lang-v1_1',
                 'revision-tools/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17',
                 'hyperframes-tools/ffmpeg/bin/ffmpeg.exe']:
        items.append((H/name,'history/h-work/'+name))
    for name in ('msyh.ttc','msyhbd.ttc'):
        items.append((Path(os.environ['WINDIR'])/'Fonts'/name, 'fonts/'+name))
    for source, dest in items:
        if not source.exists():
            raise FileNotFoundError(source)
    manifest = [dict(source=str(source), dest='runtime/'+dest) for source,dest in items]
    (HERE/'runtime-map.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2),'utf8')
    print(f'{len(manifest)} runtime sources, database snapshot complete.')


if __name__=='__main__':
    main()
