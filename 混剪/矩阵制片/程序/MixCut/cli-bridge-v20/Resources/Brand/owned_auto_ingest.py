"""Background, fail-closed review of newly discovered owned source windows."""
from runtime_paths import path as runtime_path
import hashlib
import json
import math
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

from store import BIN, DATA, atomic, sha

JOBS = DATA / '自有素材自动审查.sqlite3'
OWN = Path(os.environ.get('MIXCUT_OWNED_MEDIA_ROOT', str(runtime_path('media_library') / '万物荟工厂'))).resolve()
GENERATED = OWN / '本地自动入库'
RECHECK_WINDOW = """(status IN ('rejected','usable') AND policy<>?
                     OR status='rejected' AND reason LIKE '尾段不足 % 秒，不作为独立镜头')"""

def database():
    DATA.mkdir(parents=True, exist_ok=True)
    db=sqlite3.connect(JOBS,timeout=30)
    db.execute('PRAGMA journal_mode=WAL')
    db.execute('CREATE TABLE IF NOT EXISTS windows (sha TEXT,path TEXT,start REAL,end REAL,status TEXT,reason TEXT,PRIMARY KEY(sha,start,end))')
    columns={row[1] for row in db.execute('PRAGMA table_info(windows)')}
    if 'policy' not in columns:
        db.execute("ALTER TABLE windows ADD COLUMN policy TEXT NOT NULL DEFAULT ''")
    return db

def enqueue(path,digest,duration):
    """Create stable, nonoverlapping windows; do not restart completed work."""
    from factory_product_scope import MIN_SHOT_SECONDS
    from shot_cleanup import POLICY
    length=float(duration)
    with database() as db:
        for start in range(0,math.ceil(length),4):
            end=min(float(start+4),length)
            status,reason=('queued','') if end-start>=MIN_SHOT_SECONDS else ('rejected',f'尾段不足 {MIN_SHOT_SECONDS} 秒，不作为独立镜头')
            db.execute("INSERT OR IGNORE INTO windows(sha,path,start,end,status,reason,policy) VALUES(?,?,?,?,?,?,?)",(digest,str(Path(path).resolve()),float(start),end,status,reason,POLICY))
        db.execute(f"UPDATE windows SET status='queued',reason='旧判定重新核查',policy=? WHERE sha=? AND {RECHECK_WINDOW} AND end-start>=?",
                   (POLICY,digest,POLICY,MIN_SHOT_SECONDS))
        db.execute("UPDATE windows SET status='queued' WHERE sha=? AND status='retry'",(digest,))


def requeue_outdated():
    """Refresh automatic observations once for the current cleanup policy."""
    from factory_product_scope import MIN_SHOT_SECONDS
    from shot_cleanup import POLICY
    with database() as db:
        for digest,path,start,end in db.execute(
                f"SELECT sha,path,start,end FROM windows WHERE {RECHECK_WINDOW} AND end-start>=?",
                (POLICY,MIN_SHOT_SECONDS)).fetchall():
            source=Path(path)
            if not source.is_file() or not source.resolve().is_relative_to(OWN):
                continue
            db.execute("UPDATE windows SET status='queued',reason='旧判定重新核查',policy=? WHERE sha=? AND start=? AND end=? AND status IN ('rejected','usable')",
                       (POLICY,digest,start,end))


def launch():
    with database() as db:
        queued=db.execute("SELECT 1 FROM windows WHERE status IN ('queued','processing','retry') LIMIT 1").fetchone()
    if queued:
        flags=getattr(subprocess,'CREATE_NO_WINDOW',0)|getattr(subprocess,'DETACHED_PROCESS',0)
        subprocess.Popen([sys.executable,str(Path(__file__).resolve()),'--supervisor'],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=flags,close_fds=True)

def _run(args):
    p=subprocess.run([str(x) for x in args],capture_output=True,timeout=300,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if p.returncode: raise ValueError(p.stderr.decode('utf8','replace')[-800:])
    return p.stdout

def process(path,digest,start,end):
    from network_shots import vet_production_shot
    from factory_product_scope import eligible, owned_context
    from factory_replenish import _registration_lock
    from visual_index import connect
    if not path.is_file() or sha(path)!=digest: raise ValueError('源片不存在或指纹变化')
    root=GENERATED/digest/(f'{start:.3f}-{end:.3f}')
    root.mkdir(parents=True,exist_ok=True)
    clip=root/'window.mp4'
    info=json.loads(_run([runtime_path('ffprobe'),'-v','error','-select_streams','v:0','-show_entries','stream=color_transfer','-of','json',path]))
    transfer=(info.get('streams') or [{}])[0].get('color_transfer','')
    vf='format=yuv420p'
    if transfer in ('arib-std-b67','smpte2084'):
        vf='zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p'
    if not clip.is_file():
        _run([runtime_path('ffmpeg'),'-nostdin','-v','error','-y','-ss',start,'-i',path,'-t',end-start,'-vf',vf,'-an','-c:v','libx264','-preset','veryfast','-crf','20','-color_primaries','bt709','-color_trc','bt709','-colorspace','bt709','-metadata:s:v:0','rotate=0',clip])
    clipsha=sha(clip)
    side={'file':str(clip),'sha256':clipsha,'source':str(path),'source_sha256':digest,'source_start_seconds':start,'source_end_seconds':end}
    atomic(clip.with_name(clip.stem+'来源.json'),json.dumps(side,ensure_ascii=False,indent=2))
    context=owned_context(path)
    if not context: raise ValueError('自有素材来源路径无法确认')
    item={'file':str(clip),'sha':clipsha,'id':clipsha+'@0','start':0.,'end':end-start,
          'text':'自有工厂现场','factory_context':context}
    verified, cleanup, before = vet_production_shot(item, root/'clean')
    output=Path(verified['file']);outsha=verified['sha'];duration=verified['end']
    visual=verified['visual_evidence']; frames=[]
    description='；'.join(visual['answers'])
    for sec,answer in zip(visual['frames'],visual['answers']):
        image=_run([runtime_path('ffmpeg'),'-nostdin','-v','error','-ss',sec,'-i',output,'-frames:v','1','-vf','scale=384:384:force_original_aspect_ratio=decrease','-f','image2pipe','-c:v','mjpeg','-'])
        frames.append({'seconds':sec,'text':answer,'frame_sha256':hashlib.sha256(image).hexdigest(),'question':visual['question']})
    entry={'file':str(output),'sha256':outsha,'start':0.,'end':duration,'description':description,'category':'食品生产','scope_status':'适用','reviewed':False,'original_sha256':digest,'original_offset':start+cleanup['start_seconds'],'factory_context':context,'dosage_tags':verified.get('dosage_tags',[]),'stage_tags':verified.get('stage_tags',[]),'process_tags':verified.get('process_tags',[]),'automatic_verification':{'visual':visual,'before_cleanup':before,'cleanup':cleanup}}
    if not eligible(entry): raise ValueError('自动清理和食品范围检查未通过')
    atomic(output.with_name(output.stem+'来源.json'),json.dumps({'file':str(output),'sha256':outsha,'source':str(clip),'source_sha256':clipsha,'source_start_seconds':cleanup['start_seconds'],'source_end_seconds':cleanup['end_seconds']},ensure_ascii=False,indent=2))
    from store import connect as content_connect, settings
    from matching import import_owned
    content=content_connect()
    try:
        registered=import_owned(content,[output],'工艺','自有工厂自动画面核验素材',settings(content))
        if not registered or registered[0]['status']!='成功': raise ValueError('清理片自有素材登记失败')
    finally: content.close()
    with _registration_lock():
        inventory=DATA/'食品生产素材内容核查.json'
        data=json.loads(inventory.read_text('utf-8-sig'))
        if not any(x.get('sha256')==outsha for x in data['items']):
            data['items'].append(entry);atomic(inventory,json.dumps(data,ensure_ascii=False,indent=2))
    with connect() as db:
        db.execute('INSERT OR REPLACE INTO observations(sha,start,end,path,source_kind,previous_description,frames_json,status,reason,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)',(outsha,0.,duration,str(output),'owned',description,json.dumps(frames,ensure_ascii=False),'observed','',str(__import__('time').time())))
        db.execute('INSERT OR IGNORE INTO aliases VALUES (?,?)',(outsha,str(output)));db.commit()
    return str(output)

def worker():
    # A byte lock ensures only one expensive model/OCR worker across launches.
    import msvcrt
    DATA.mkdir(parents=True,exist_ok=True)
    with (DATA/'自有素材自动审查.lock').open('a+b') as lock:
        lock.seek(0);lock.write(b'0');lock.flush();lock.seek(0)
        try: msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError: return
        try:
            with database() as db:
                db.execute("UPDATE windows SET status='queued',reason='上次中断，重新审查' WHERE status='processing'")
            while True:
                with database() as db:
                    row=db.execute("SELECT sha,path,start,end FROM windows WHERE status='queued' ORDER BY rowid LIMIT 1").fetchone()
                    if not row:
                        retry=db.execute("SELECT 1 FROM windows WHERE status='retry' LIMIT 1").fetchone()
                        if not retry: break
                        # Avoid spinning against a GPU held by another app.
                        import time
                        time.sleep(60)
                        db.execute("UPDATE windows SET status='queued' WHERE status='retry'")
                        continue
                    db.execute("UPDATE windows SET status='processing' WHERE sha=? AND start=? AND end=?",(row[0],row[2],row[3]))
                try: detail=process(Path(row[1]),row[0],row[2],row[3]);status='usable'
                except Exception as exc:
                    detail=str(exc) or type(exc).__name__
                    status='retry' if isinstance(exc,(TimeoutError,subprocess.TimeoutExpired)) or any(x in detail.lower() for x in ('timed out','timeout','显卡由','模型不可用')) else 'rejected'
                # A concurrent human review may have closed the window while
                # OCR was running; never overwrite that final decision.
                with database() as db: db.execute("UPDATE windows SET status=?,reason=? WHERE sha=? AND start=? AND end=? AND status='processing'",(status,detail,row[0],row[2],row[3]))
        finally:
            lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)

def supervisor():
    import msvcrt, time
    DATA.mkdir(parents=True,exist_ok=True)
    with (DATA/'自有素材自动调度.lock').open('a+b') as lock:
        lock.seek(0);lock.write(b'0');lock.flush();lock.seek(0)
        try: msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError: return
        try:
            while True:
                with database() as db:
                    pending=db.execute("SELECT 1 FROM windows WHERE status IN ('queued','processing','retry') LIMIT 1").fetchone()
                if not pending: break
                worker()
                time.sleep(60)
        finally:
            lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)

if __name__=='__main__':
    if '--worker' in sys.argv: worker()
    if '--supervisor' in sys.argv: supervisor()
