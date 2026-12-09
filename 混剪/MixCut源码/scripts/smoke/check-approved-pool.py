"""Read-only downstream gate and all 125 durations; never runs batch or export."""
import itertools
import json
import os
import pathlib
import sqlite3
import sys

data = pathlib.Path(os.environ['MIXCUT_CONTENT_DATA']).resolve()
if str(data).lower() != r'c:\stage05data':
    raise RuntimeError('Only the guest acceptance library is permitted')
sys.path.insert(0, r'C:\MixCutInstalled\Resources\Brand')
import scripts, store
db = sqlite3.connect((data / 'content.sqlite3').as_uri() + '?mode=ro', uri=True)
db.row_factory = sqlite3.Row
refs = db.execute('SELECT id,rev,data FROM refs').fetchall()
if len(refs) != 1:
    raise RuntimeError('Expected exactly one acceptance template')
row = refs[0]
ref = {**json.loads(row['data']), 'id': row['id'], 'rev': row['rev']}
settings = db.execute('SELECT rev,data FROM settings WHERE id=1').fetchone()
cfg = {**json.loads(settings['data']), 'rev': settings['rev'], 'rules': store.rules()}
try:
    pool = scripts.approved_pool(ref, cfg)
except ValueError as exc:
    if '--expect-blocked' not in sys.argv:
        raise
    print(json.dumps({'passed': True, 'blocked': True, 'reason': str(exc), 'batch_or_export_invoked': False}, ensure_ascii=False))
    sys.exit(0)
if '--expect-blocked' in sys.argv:
    raise RuntimeError('Unapproved pool unexpectedly passed')
combinations = [{'keys': keys, 'seconds': scripts.combo_seconds(keys, pool)} for keys in itertools.product(
    *(tuple(f'{kind}{i}' for i in range(1, 6)) for kind in 'HME'))]
durations = [row['seconds'] for row in combinations]
assert len(durations) == 125 and all(45 <= d <= 70 for d in durations)
print(json.dumps({'passed': True, 'counts': {k: sum(i.startswith(k) for i in pool) for k in 'HME'},
                  'combination_count': len(durations), 'combinations': combinations, 'minimum_seconds': min(durations),
                  'maximum_seconds': max(durations), 'batch_or_export_invoked': False}, ensure_ascii=False))
