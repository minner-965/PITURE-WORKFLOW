"""Durable retry queue for user-requested writing, separate from production enablement."""
import json
import sqlite3
import time
import uuid
from writing_model import WritingWaitError

LEASE_SECONDS=3600
BASE_DELAY=60
MAX_DELAY=3600


def ensure(db):
    db.execute('''CREATE TABLE IF NOT EXISTS writing_jobs(
        id TEXT PRIMARY KEY, ref_id TEXT NOT NULL, request TEXT NOT NULL,
        ref_rev INTEGER NOT NULL, settings_rev INTEGER NOT NULL,
        status TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
        next_at REAL NOT NULL, lease_until REAL, lease_token TEXT,
        message TEXT NOT NULL, created_at REAL NOT NULL, updated_at REAL NOT NULL)''')
    db.execute('CREATE INDEX IF NOT EXISTS writing_jobs_due ON writing_jobs(status,next_at)')


def _revision(db,ref_id):
    row=db.execute('SELECT rev FROM refs WHERE id=?',(ref_id,)).fetchone()
    settings=db.execute('SELECT rev FROM settings WHERE id=1').fetchone()
    if row is None or settings is None: raise ValueError('对标素材或写作设置不存在')
    return int(row[0]),int(settings[0])


def defer(db,p,error):
    if p.get('action') not in ('v2-generate','v2-rewrite','v2-publish-generate','v2-edit','extract'): raise ValueError('未知写作等待操作')
    ref_id=p.get('ref_id') or p.get('id')
    if not isinstance(ref_id,str) or not ref_id:raise ValueError('等待写稿缺少素材编号')
    payload=json.dumps(p,ensure_ascii=False,sort_keys=True,separators=(',',':'))
    now=time.time()
    if db.in_transaction: db.rollback()
    with db:
        db.execute("BEGIN IMMEDIATE")
        ensure(db)
        rev,cfg=_revision(db,ref_id)
        row=db.execute("SELECT id,status FROM writing_jobs WHERE ref_id=? AND request=? AND ref_rev=? AND settings_rev=? AND status IN ('waiting','running') ORDER BY created_at DESC LIMIT 1",(ref_id,payload,rev,cfg)).fetchone()
        if row:return dict(job_id=row[0],status='waiting',message='写作暂不可用，已保留原请求并等待重试。')
        job_id=uuid.uuid4().hex
        db.execute('INSERT INTO writing_jobs VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',(job_id,ref_id,payload,rev,cfg,'waiting',0,now+BASE_DELAY,None,None,str(error),now,now))
    return dict(job_id=job_id,status='waiting',message=f'{error}。已保留原请求并等待重试。')


def list_jobs(db,limit=50):
    ensure(db)
    rows=db.execute('SELECT id,ref_id,status,attempts,next_at,message,created_at,updated_at FROM writing_jobs ORDER BY updated_at DESC LIMIT ?', (max(1,min(int(limit),200)),)).fetchall()
    return [dict(zip(('job_id','ref_id','status','attempts','next_at','message','created_at','updated_at'),row)) for row in rows]


def resume(db,dispatch):
    now=time.time();lease=uuid.uuid4().hex
    if db.in_transaction: db.commit()
    try:
        db.execute('BEGIN IMMEDIATE');ensure(db)
        # One active request globally, including across separate app processes.
        active=db.execute("SELECT 1 FROM writing_jobs WHERE status='running' AND lease_until>? LIMIT 1",(now,)).fetchone()
        if active:db.commit();return dict(status='waiting',message='写作任务正在执行。')
        db.execute("UPDATE writing_jobs SET status='waiting',lease_until=NULL,lease_token=NULL WHERE status='running' AND lease_until<=?",(now,))
        row=db.execute("SELECT id,ref_id,request,ref_rev,settings_rev,attempts FROM writing_jobs WHERE status='waiting' AND next_at<=? ORDER BY created_at,id LIMIT 1",(now,)).fetchone()
        if row is None:
            pending=db.execute("SELECT id,next_at FROM writing_jobs WHERE status='waiting' ORDER BY next_at LIMIT 1").fetchone()
            db.commit()
            return dict(status='waiting',job_id=pending[0],next_at=pending[1],message='写作任务等待重试。') if pending else dict(status='idle',message='没有等待中的写作任务。')
        job,ref_id,payload,rev,cfg,attempts=row
        try: current=_revision(db,ref_id)
        except ValueError:current=None
        if current!=(rev,cfg):
            db.execute("UPDATE writing_jobs SET status='failed',message=?,updated_at=? WHERE id=?",('素材或设置已更新，旧请求不再重试。',now,job));db.commit()
            return dict(status='failed',job_id=job,message='素材或设置已更新，旧请求不再重试。')
        db.execute("UPDATE writing_jobs SET status='running',attempts=attempts+1,lease_until=?,lease_token=?,updated_at=? WHERE id=?",(now+LEASE_SECONDS,lease,now,job));db.commit()
    except Exception:
        db.rollback();raise
    try:
        result=dispatch(json.loads(payload))
    except WritingWaitError as err:
        if db.in_transaction:db.rollback()
        delay=min(MAX_DELAY,BASE_DELAY*2**min(attempts+1,6));now=time.time()
        with db:
            db.execute("UPDATE writing_jobs SET status='waiting',next_at=?,lease_until=NULL,lease_token=NULL,message=?,updated_at=? WHERE id=? AND status='running' AND lease_token=?",(now+delay,str(err),now,job,lease))
        return dict(status='waiting',job_id=job,message='写作仍暂不可用，将稍后重试。')
    except Exception as err:
        now=time.time()
        if db.in_transaction:db.rollback()
        with db:db.execute("UPDATE writing_jobs SET status='failed',lease_until=NULL,lease_token=NULL,message=?,updated_at=? WHERE id=? AND status='running' AND lease_token=?",(str(err),now,job,lease))
        return dict(status='failed',job_id=job,message=str(err) or '写作任务失败。')
    now=time.time()
    with db:db.execute("UPDATE writing_jobs SET status='finished',lease_until=NULL,lease_token=NULL,message=?,updated_at=? WHERE id=? AND status='running' AND lease_token=?",('写作完成。',now,job,lease))
    return dict(status='finished',job_id=job,message='写作完成。',result=result)
