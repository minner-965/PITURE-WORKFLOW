"""Music commands shared by the desktop and CLI bridge."""
import json
from pathlib import Path
import music_intake as intake
from music_rotation import withdraw_music


def dispatch(db, p):
    op=p['action']
    if op=='v2-music-list':
        rules=json.loads(intake.RULES.read_text('utf-8-sig'))['music']
        excluded={x[0] for x in db.execute('SELECT track FROM music_withdrawn')} if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='music_withdrawn'").fetchone() else set()
        root=Path(rules['library_root'])
        tracks=[{'track':v,'path':str(root/v),'status':'已撤回' if v in excluded or Path(v).name in excluded else '轮换中'} for v in (p.name for p in sorted(root.iterdir()) if p.is_file() and p.suffix.lower() in ('.mp3','.m4a'))]
        pending=[]
        if intake.LIBRARY.exists():
            for f in intake.LIBRARY.glob('*.json'):
                try:
                    candidate=json.loads(f.read_text('utf8'))
                    if candidate.get('sha256') and candidate.get('status'): pending.append(candidate)
                except (OSError,ValueError): continue
        return {'tracks':tracks,'candidates':pending}
    if op=='v2-music-search': return {'items':intake.search_music(p.get('keyword',''))}
    if op=='v2-music-import': return intake.import_candidate(p.get('source',''),p.get('title',''),p.get('author',''),p.get('source_url',''))
    if op=='v2-music-approve': return intake.approve_candidate(p.get('sha256',''))
    if op=='v2-music-withdraw': return withdraw_music(db,p.get('track',''),p.get('reason',''))
    raise ValueError('未知配乐操作')
