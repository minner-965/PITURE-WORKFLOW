"""Durable one-approved-script-per-batch production queue."""
import json
import os
import re
from pathlib import Path
import sqlite3
import uuid
from contextlib import contextmanager, closing
from datetime import datetime, timezone, timedelta
import subprocess

from store import DATA, ROOT, NATIVE, atomic, load_ref, settings


def now(): return datetime.now(timezone.utc).isoformat()


def ensure(db):
    db.execute("""CREATE TABLE IF NOT EXISTS script_pipeline_options
        (id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER NOT NULL DEFAULT 0)""")
    db.execute('INSERT OR IGNORE INTO script_pipeline_options(id,enabled) VALUES(1,0)')
    db.execute("""CREATE TABLE IF NOT EXISTS script_pipeline_tasks
        (task_id TEXT PRIMARY KEY, ref_id TEXT NOT NULL, variant_id TEXT NOT NULL,
         approval_id TEXT NOT NULL UNIQUE, text_hash TEXT NOT NULL, title TEXT NOT NULL,
         status TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, reason TEXT NOT NULL DEFAULT '',
         batch_id TEXT, retraction_pending INTEGER NOT NULL DEFAULT 0,
         created_at TEXT NOT NULL, updated_at TEXT NOT NULL, log_json TEXT NOT NULL DEFAULT '[]')""")
    db.execute('''CREATE TABLE IF NOT EXISTS script_pipeline_abandoned
        (ref_id TEXT NOT NULL,variant_id TEXT NOT NULL,reason TEXT NOT NULL,created_at TEXT NOT NULL,
         PRIMARY KEY(ref_id,variant_id))''')
    columns={row[1] for row in db.execute('PRAGMA table_info(script_pipeline_tasks)')}
    for column, definition in [('log_json',"TEXT NOT NULL DEFAULT '[]'"), ('next_at',"TEXT NOT NULL DEFAULT ''"), ('transient_count','INTEGER NOT NULL DEFAULT 0'), ('last_stage',"TEXT NOT NULL DEFAULT ''"),
                               ('material_waiting','INTEGER NOT NULL DEFAULT 0'), ('material_review','INTEGER NOT NULL DEFAULT 0')]:
        if column not in columns: db.execute('ALTER TABLE script_pipeline_tasks ADD COLUMN '+column+' '+definition)


class DraftAbandoned(ValueError):
    pass


def require_not_abandoned(db, ref_id, variant_id):
    """A withdrawn draft is terminal across approvals and every entry point."""
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='script_pipeline_abandoned'").fetchone() and db.execute(
            'SELECT 1 FROM script_pipeline_abandoned WHERE ref_id=? AND variant_id=?',(ref_id,variant_id)).fetchone():
        raise DraftAbandoned('该稿已放弃，不能重新排队或制作')
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='script_pipeline_tasks'").fetchone():
        return
    if db.execute("SELECT 1 FROM script_pipeline_tasks WHERE ref_id=? AND variant_id=? AND status='已放弃' LIMIT 1",(ref_id,variant_id)).fetchone():
        raise DraftAbandoned('该稿已放弃，不能重新排队或制作')


def abandon(db, ref_id, variant_id, reason):
    """Mark all local tasks terminal within the caller's transaction."""
    ensure(db)
    db.execute('INSERT OR IGNORE INTO script_pipeline_abandoned(ref_id,variant_id,reason,created_at) VALUES(?,?,?,?)',
               (ref_id,variant_id,str(reason or '飞书审核放弃'),now()))
    db.execute("""UPDATE script_pipeline_tasks SET status='已放弃',reason=?,
        retraction_pending=CASE WHEN batch_id IS NOT NULL THEN 1 ELSE retraction_pending END,
        material_waiting=0,material_review=0,next_at='',updated_at=?
        WHERE ref_id=? AND variant_id=? AND status NOT IN ('已放弃','已发布')""",
        (str(reason or '飞书审核放弃'),now(),ref_id,variant_id))
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='material_render_rounds'").fetchone():
        db.execute("""UPDATE material_render_rounds SET phase='abandoned'
            WHERE phase NOT IN ('completed','abandoned') AND approval IN
            (SELECT approval_id FROM script_pipeline_tasks WHERE ref_id=? AND variant_id=?)""",
            (ref_id,variant_id))


def enqueue(db, ref, variant):
    """Called in the same SQLite transaction as the human approval save."""
    decision=variant.get('approval') or {}
    require_not_abandoned(db,ref['id'],variant['id'])
    if variant.get('status') != '已通过' or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', str(decision.get('id') or '')):
        raise ValueError('仅可排入已通过稿件')
    timestamp=now(); task_id='script-'+decision['id']
    db.execute("""INSERT OR IGNORE INTO script_pipeline_tasks
        (task_id,ref_id,variant_id,approval_id,text_hash,title,status,created_at,updated_at)
        VALUES(?,?,?,?,?,?,'排队',?,?)""",
        (task_id,ref['id'],variant['id'],decision['id'],decision['text_hash'],
         ''.join(variant.get('title_lines') or []),timestamp,timestamp))
    return task_id


def enqueue_existing(db, ref_id, variant_id, approval_id):
    """Explicitly queue a preexisting approval without changing its record."""
    import v2_batches
    ensure(db); db.commit()
    try:
        db.execute('BEGIN IMMEDIATE')
        ref, variant, decision=v2_batches.approved(db,{'ref_id':ref_id,'variant_id':variant_id},settings(db))
        if decision.get('id') != approval_id:
            raise ValueError('审批号已变化，请重新核对')
        existing=db.execute('SELECT task_id,status,ref_id,variant_id FROM script_pipeline_tasks WHERE approval_id=?',(approval_id,)).fetchone()
        if existing and (existing['ref_id']!=ref_id or existing['variant_id']!=variant_id):
            raise ValueError('审批号已关联其他稿件')
        if existing and existing['status'] in ('已取消','已放弃'):
            raise ValueError('该审批对应任务已取消，请重新审批后再制作')
        task_id=enqueue(db,ref,variant)
        db.commit()
    except Exception:
        db.rollback(); raise
    refresh(db,task_id=task_id)
    return status(db)


def invalidate(db, ref_id, variant_id):
    """Invalidate changed/rejected approvals; the publishing worker handles withdrawal."""
    db.execute("""UPDATE script_pipeline_tasks SET status='已取消', reason='稿件撤回或正文发生变化',
        retraction_pending=CASE WHEN batch_id IS NOT NULL THEN 1 ELSE 0 END,updated_at=?
        WHERE ref_id=? AND variant_id=? AND status NOT IN ('已取消','已放弃','已发布')""", (now(),ref_id,variant_id))


def invalidate_stale(db, ref):
    """Withdraw active work if a source operation removes or changes its approval."""
    import v2_batches
    variants={v.get('id'):v for v in (ref.get('v2') or {}).get('variants',[])}
    for row in db.execute("SELECT * FROM script_pipeline_tasks WHERE ref_id=? AND status NOT IN ('已取消','已放弃','已发布')",(ref['id'],)).fetchall():
        variant=variants.get(row['variant_id']); approval=(variant or {}).get('approval') or {}
        if (not variant or variant.get('status')!='已通过' or approval.get('id')!=row['approval_id']
                or approval.get('text_hash')!=row['text_hash'] or v2_batches.script_hash(variant)!=row['text_hash']):
            invalidate(db,ref['id'],row['variant_id'])


def _task(row, db=None):
    t=dict(row); status=t['status']; batch=t.get('batch_id')
    names=['排队','配音','选镜','补素材','出片','质检','已送收件']
    stage=status if status in names else t.get('last_stage') or '排队'
    index=names.index(stage) if stage in names else 0
    stages=[{'name':name,'status':('已完成' if i<index or status in ('已送收件','已发布') or (status=='已出片待看片' and i==index) else '进行中' if i==index and status not in ('待处理','已取消','已放弃') else '待处理' if i==index and status=='待处理' else status if i==index and status in ('已取消','已放弃') else '待开始')} for i,name in enumerate(names)]
    outputs={'batch_id':batch} if batch else {}
    if db is not None and batch:
        record=db.execute('SELECT data FROM script_batches WHERE id=?',(batch,)).fetchone()
        if record:
            try:
                batch_data=json.loads(record[0]); film=(batch_data.get('items') or [{}])[0].get('film') or {}
                if film:
                    outputs['film']=film
                    if batch_data.get('output_dir') and film.get('file'):
                        outputs['film_path']=str(Path(batch_data['output_dir'])/film['file'])
            except (ValueError,TypeError,IndexError,AttributeError): pass
    return {**t,'status_label':status,'stages':stages,'log_tail':json.loads(t.get('log_json') or '[]'),
            'outputs':outputs}


def status(db):
    from feishu_review import abandonment_attention
    ensure(db)
    rows=[_task(row,db) for row in db.execute('SELECT * FROM script_pipeline_tasks ORDER BY created_at DESC')]
    # Publication is owned by the publishing database; project it read-only.
    native=Path(os.environ.get('MIXCUT_CONTENT_NATIVE_DB',str(NATIVE/'mixcut.db')))
    if native.is_file():
        try:
            with closing(sqlite3.connect(native.resolve().as_uri()+'?mode=ro',uri=True)) as publishing:
                for item in rows:
                    if item['status'] != '已送收件' or not item.get('batch_id'): continue
                    results=[{'platform':r[0],'status':r[1],'error':r[2]} for r in publishing.execute(
                        'SELECT Platform,Status,Error FROM PublishTasks WHERE BatchKey=?',(item['batch_id'],))]
                    if not results: continue
                    item['outputs']['publishing']=results
                    states={r['status'] for r in results}
                    item['status']=('待处理' if 'failed' in states else '已发布' if 'published' in states else '发布中' if 'publishing' in states else '已排期' if 'confirmed' in states else item['status'])
                    if 'failed' in states:
                        item['reason']='；'.join((r['platform']+': '+str(r['error'] or '发布失败')) for r in results if r['status']=='failed')
                        item['log_tail']=(item['log_tail']+[item['reason']])[-20:]
                    item['status_label']=item['status']
                    item['stages'].append({'name':'发布','status':item['status']})
                    write_dashboard(item)
        except (OSError,sqlite3.Error):
            pass  # The content queue remains available if publishing is not installed yet.
    # Project stale identities without rewriting the production database or
    # touching signed-off files; published tasks remain historical records.
    from render import require_current_voice
    for item in rows:
        film = item.get('outputs', {}).get('film')
        if not film or item['status'] in ('已发布', '已取消', '已放弃'):
            continue
        try:
            require_current_voice(film)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            item['status'] = item['status_label'] = '需重做'
            item['reason'] = str(exc)
            item['outputs']['voice_current'] = False
    counts={key:0 for key in ('待审','排队','制作中','配音','选镜','补素材','出片','质检','已送收件','已排期','发布中','已发布','待处理','已取消','已放弃')}
    for item in rows: counts[item['status']]=counts.get(item['status'],0)+1
    # Read only: preexisting approvals are not enrolled merely by viewing status.
    pending_items=[]
    for row in db.execute('SELECT id,data FROM refs'):
        try:
            ref=json.loads(row[1])
            for variant in (ref.get('v2') or {}).get('variants',[]):
                if variant.get('status','待审批')=='待审批':
                    pending_items.append({'ref_id':row[0], 'variant_id':variant.get('id'), 'title':''.join(variant.get('title_lines') or [])})
        except (ValueError,TypeError,AttributeError): pass
    counts['待审']=len(pending_items)
    attention=abandonment_attention(db)
    counts['待处理']+=len(attention)
    return {'enabled':bool(db.execute('SELECT enabled FROM script_pipeline_options WHERE id=1').fetchone()[0]),
            'counts':counts,'tasks':rows,'pending_items':pending_items,'feishu_abandonment_attention':attention,
            'retractions':[{'task_id':x['task_id'],'batch_id':x['batch_id']} for x in rows if x['retraction_pending'] and x['batch_id']]}


def toggle(db, enabled):
    if type(enabled) is not bool: raise ValueError('自动出片开关须为布尔值')
    ensure(db)
    with db: db.execute('UPDATE script_pipeline_options SET enabled=? WHERE id=1',(int(enabled),))
    return status(db)


def action(db, task_id, operation):
    ensure(db)
    with db:
        row=db.execute('SELECT * FROM script_pipeline_tasks WHERE task_id=?',(task_id,)).fetchone()
        if not row: raise ValueError('没有这个制片任务')
        if row['status']=='已放弃': raise ValueError('任务已放弃，不能重试或取消')
        if operation=='cancel':
            db.execute("UPDATE script_pipeline_tasks SET status='已取消',reason='已由用户取消', retraction_pending=CASE WHEN batch_id IS NOT NULL THEN 1 ELSE 0 END,updated_at=? WHERE task_id=?",(now(),task_id))
        elif operation=='retry':
            if row['status']!='待处理': raise ValueError('只有待处理任务可重试')
            db.execute("UPDATE script_pipeline_tasks SET status='排队',attempts=0,reason='',updated_at=? WHERE task_id=?",(now(),task_id))
        else: raise ValueError('仅支持重试或取消')
    refresh(db,task_id=task_id)
    return status(db)


def retracted(db, task_id):
    ensure(db)
    with db: db.execute('UPDATE script_pipeline_tasks SET retraction_pending=0,updated_at=? WHERE task_id=?',(now(),task_id))
    return status(db)


@contextmanager
def lease():
    """One process can work at a time; the OS releases the lease on crash."""
    DATA.mkdir(parents=True,exist_ok=True)
    with (DATA/'.script-pipeline.lock').open('a+b') as stream:
        stream.seek(0)
        if os.name=='nt':
            import msvcrt
            try: msvcrt.locking(stream.fileno(),msvcrt.LK_NBLCK,1)
            except OSError: yield False; return
        else:
            import fcntl
            try: fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError: yield False; return
        try: yield True
        finally:
            stream.seek(0)
            if os.name=='nt': msvcrt.locking(stream.fileno(),msvcrt.LK_UNLCK,1)
            else: fcntl.flock(stream,fcntl.LOCK_UN)


@contextmanager
def bounded_gpu_wait():
    """Yield the serial queue when another process owns the GPU."""
    key='MIXCUT_GPU_WAIT_SECONDS'
    previous=os.environ.get(key)
    os.environ[key]='8'
    try:
        yield
    finally:
        if previous is None: os.environ.pop(key,None)
        else: os.environ[key]=previous


def write_dashboard(task):
    folder=Path(os.environ.get('MIXCUT_PIPELINE_DASHBOARD',str(ROOT/'矩阵制片/看板/mixcut')))
    doc={'task_id':task['task_id'],'pipeline':'mixcut','title':task['title'],'status':task['status'],
         'stages':task['stages'],'overall_progress': 1.0 if task['status'] in ('已送收件','已发布') else {'排队':0.0,'制作中':0.05,'配音':0.15,'选镜':0.35,'补素材':0.45,'出片':0.60,'质检':0.85}.get(task.get('last_stage') or task['status'],0.0),
         'eta_seconds':None,'log_tail':task['log_tail'],'outputs':task['outputs'],'updated_at':task['updated_at']}
    atomic(folder/(task['task_id']+'.json'),json.dumps(doc,ensure_ascii=False,indent=2))


def refresh(db, ref_id=None, variant_id=None, task_id=None):
    sql='SELECT * FROM script_pipeline_tasks WHERE 1=1'; params=[]
    for key,value in (('ref_id',ref_id),('variant_id',variant_id),('task_id',task_id)):
        if value is not None: sql+=' AND '+key+'=?'; params.append(value)
    for row in db.execute(sql,params).fetchall(): write_dashboard(_task(row,db))


def _set(db, task_id, **fields):
    fields['updated_at']=now()
    if fields.get('status') in ('配音','选镜','补素材','出片','质检','已送收件'): fields['last_stage']=fields['status']
    if fields.get('reason'):
        old=db.execute('SELECT log_json FROM script_pipeline_tasks WHERE task_id=?',(task_id,)).fetchone()
        logs=json.loads(old[0] or '[]') if old else []
        fields['log_json']=json.dumps((logs+[fields['reason']])[-20:],ensure_ascii=False)
    with db:
        cur=db.execute('UPDATE script_pipeline_tasks SET '+','.join(k+'=?' for k in fields)+" WHERE task_id=? AND status NOT IN ('已取消','已放弃')",(*fields.values(),task_id))
        if not cur.rowcount:
            raise ValueError('任务已取消或放弃')
    row=db.execute('SELECT * FROM script_pipeline_tasks WHERE task_id=?',(task_id,)).fetchone()
    task=_task(row,db);write_dashboard(task);return task


def colleague_workstation():
    if os.environ.get('MIXCUT_WORKSTATION_MODE') == 'colleague':
        return True
    native_db = Path(os.environ.get('MIXCUT_CONTENT_NATIVE_DB') or NATIVE/'mixcut.db')
    try:
        return json.loads(native_db.with_name('settings.json').read_text(encoding='utf-8-sig')).get('workstation_mode') == 'colleague'
    except FileNotFoundError:
        return False


def _feishu_claim(db, task, secret, colleague=False):
    import hashlib
    from feishu_adapter import FeishuAdapter, parse_table_url
    from feishu_studio import config
    import feishu_review as review
    binding = db.execute("""SELECT record_id, local_hash, state FROM feishu_review_jobs
        WHERE draft_id=? AND ref_id=?""", (task['variant_id'], task['ref_id'])).fetchone() if db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='feishu_review_jobs'").fetchone() else None
    if not binding or not binding[0]:
        if colleague: raise ValueError('同事电脑只制作本人在飞书通过的工厂口播')
        return lambda: None
    if binding[2] != '已通过': raise ValueError('本地没有生效的飞书审批')
    cfg = config(db)
    ref = load_ref(db, task['ref_id'])
    if colleague and (not cfg.get('submitter_id') or not ref or ref.get('submission_source') != '同事'
                      or ref.get('submitter_id') != cfg['submitter_id']):
        raise ValueError('该稿不属于当前电脑的投稿人')
    directory = cfg.get('feishu_claim_directory','')
    machine = (os.environ.get('MIXCUT_WORKSTATION_NAME') or os.environ.get('COMPUTERNAME') or '').strip()
    if not directory.startswith('\\\\') or not machine or not secret: raise ValueError('缺少共享目录、电脑名或凭据')
    token, table = parse_table_url(cfg['table_url']); adapter = FeishuAdapter(cfg['app_id'], secret)
    def verify(*, allow_unclaimed=False):
        record = adapter.get_record(token, table, binding[0])
        fields = record.get('fields') or {}
        owner = str(fields.get('出片电脑') or '').strip()
        if (record.get('record_id') != binding[0] or fields.get('稿件编号') != task['variant_id']
                or fields.get('审核状态') != '通过'
                or review._content_hash(review._remote_content(record)) != binding[1]):
            raise ValueError('飞书审批状态或正文已变化')
        if owner.casefold() != machine.casefold() and (owner or not allow_unclaimed):
            raise ValueError('稿件已由另一台出片电脑认领')
        return owner

    verify(allow_unclaimed=True)
    identity_file = DATA/'feishu-machine-id'; identity_file.parent.mkdir(parents=True,exist_ok=True)
    try:
        with identity_file.open('x',encoding='ascii') as file: file.write(uuid.uuid4().hex)
    except FileExistsError: pass
    identity = identity_file.read_text(encoding='ascii').strip()
    if not re.fullmatch(r'[0-9a-f]{32}',identity): raise ValueError('本机认领身份无效')
    name = hashlib.sha256((token+'\0'+table+'\0'+binding[0]).encode('utf8')).hexdigest()+'.json'; claim = Path(directory)/name
    expected = {'machine_id':identity,'machine_name':machine}
    try:
        with claim.open('x',encoding='utf8') as file: json.dump(expected,file,ensure_ascii=False); file.flush(); os.fsync(file.fileno())
    except FileExistsError: pass
    with claim.open('r',encoding='utf8') as file: owner = json.load(file)
    if owner != expected: raise ValueError('稿件已由其他电脑认领')
    if not verify(allow_unclaimed=True):
        adapter.update_record(token, table, binding[0], {'出片电脑':machine})
    verify()
    return verify


def step(db, model=None, *, review_task_id=None, approved_task_id=None, app_secret=''):
    """Run the queue, or finish exactly one specified approval for local review."""
    import v2_batches
    ensure(db); db.commit()
    colleague = colleague_workstation()
    enabled = bool(db.execute('SELECT enabled FROM script_pipeline_options WHERE id=1').fetchone()[0])
    if review_task_id is None and approved_task_id is None and not enabled and not db.execute(
            "SELECT 1 FROM script_pipeline_tasks WHERE material_waiting=1 AND material_review=1 AND status='待处理'").fetchone():
        return {'worked':False,'reason':'自动出片已暂停'}
    with lease() as acquired:
        if not acquired: return {'worked':False,'reason':'其他进程正在制作'}
        waiting = None
        requested_task = approved_task_id or review_task_id
        waiting_rows = db.execute("""SELECT task_id,material_review FROM script_pipeline_tasks
            WHERE status='待处理' AND material_waiting=1 AND (? OR material_review=1)
              AND (? IS NULL OR task_id=?) ORDER BY updated_at""",
            (enabled,requested_task,requested_task)).fetchall()
        if waiting_rows and not colleague:
            from material_search import verification_status
            if not any(event.get('platform') == '抖音' for event in verification_status()):
                waiting = waiting_rows[0]
                if waiting['material_review']:
                    review_task_id = waiting['task_id']
                _set(db,waiting['task_id'],status='补素材',material_waiting=0,reason='平台验证已通过，继续补素材')
        if not enabled and review_task_id is None and approved_task_id is None:
            return {'worked':False,'reason':'自动出片已暂停'}
        if approved_task_id is not None:
            review_task_id = approved_task_id
        candidates=db.execute("""SELECT * FROM script_pipeline_tasks
            WHERE status IN ('排队','制作中','配音','选镜','补素材','出片','质检')
              AND (? IS NULL OR task_id=?) AND (next_at='' OR next_at<=?)
            ORDER BY CASE WHEN task_id=? THEN -1 WHEN status='排队' THEN 1 ELSE 0 END, created_at""",
            (review_task_id,review_task_id,now(),waiting['task_id'] if waiting else '')).fetchall()
        blocked = '没有排队任务'
        for candidate in candidates:
            task = dict(candidate)
            try:
                verify_feishu = _feishu_claim(db, task, app_secret, colleague)
            except ValueError as error:
                blocked = str(error)
            except Exception:
                blocked = '无法确认飞书认领。请检查共享目录、飞书连接和出片电脑。'
            else:
                break
        else:
            return {'worked':False,'reason':blocked}
        key=task['task_id']; batch_id=task['batch_id'] or ('auto-'+task['approval_id'])

        def on_stage(stage, detail=''):
            verify_feishu()
            _set(db,key,status=stage,reason=detail)

        if task['status']=='排队' and task['attempts'] and task['reason'].startswith('配音待处理：'):
            return {'worked':True,'task':_set(db,key,status='待处理',reason=task['reason'])}
        try:
            item={'ref_id':task['ref_id'],'variant_id':task['variant_id'],'approval_id':task['approval_id'],'text_hash':task['text_hash']}
            v2_batches.approved(db,item,settings(db))
            _set(db,key,status='制作中',batch_id=batch_id,reason='')
            batch=v2_batches.create_batch(db,task['title'],[item],batch_id=batch_id)
            if batch['status'] not in ('已出片','已送收件目录'):
                # A restarted in-flight attempt retains its number; a crash is
                # not another failed production attempt.
                if task['status']=='排队':
                    with db: db.execute('UPDATE script_pipeline_tasks SET attempts=attempts+1 WHERE task_id=?',(key,))
                with bounded_gpu_wait():
                    batch=v2_batches.render(db,batch_id,model,enforce_qc=True,on_stage=on_stage)
            elif batch['status']=='已出片':
                film=(batch['items'][0].get('film') or {})
                from render import require_current_voice
                try:
                    require_current_voice(film)
                    voice_stale = False
                except (OSError, ValueError, KeyError, TypeError):
                    voice_stale = True
                if voice_stale:
                    with bounded_gpu_wait():
                        batch=v2_batches.render(db,batch_id,model,enforce_qc=True,on_stage=on_stage)
                    film=(batch['items'][0].get('film') or {})
                findings=(film.get('quality_check') or {}).get('findings') or []
                repairable=[f for f in findings if (f.get('repair')=='replace_shot' and type(f.get('shot_index')) is int)
                            or (f.get('repair')=='rerecord_line' and type(f.get('line_index')) is int)]
                if findings and len(repairable)==len(findings) and task['attempts']<3:
                    _,draft,_=v2_batches.approved(db,item,settings(db))
                    shot_indices=[f['shot_index'] for f in repairable if f['repair']=='replace_shot']
                    # A split direction can map to several output shots; do not guess its index.
                    if any(x >= len(draft.get('shots') or []) for x in shot_indices) or any(x.get('segments') for x in (draft.get('shot_files') or []) if isinstance(x,dict)):
                        raise ValueError('质检定位到拆分镜头，无法安全自动替换')
                    repair={'shot_indices':shot_indices,
                            'line_seeds':{f['line_index']:min(45,42+task['attempts']) for f in repairable if f['repair']=='rerecord_line'}}
                    with db: db.execute('UPDATE script_pipeline_tasks SET attempts=attempts+1 WHERE task_id=?',(key,))
                    with bounded_gpu_wait():
                        batch=v2_batches.render(db,batch_id,model,redo_variant=task['variant_id'],enforce_qc=True,
                            on_stage=on_stage,repair=repair)
            if batch['status']=='已送收件目录':
                from render import require_current_voice
                for existing in batch['items']:
                    require_current_voice(existing.get('film') or {})
            current=db.execute('SELECT status FROM script_pipeline_tasks WHERE task_id=?',(key,)).fetchone()
            if not current or current[0] in ('已取消','已放弃'): return {'worked':True,'task':_task(db.execute('SELECT * FROM script_pipeline_tasks WHERE task_id=?',(key,)).fetchone())}
            # Never hand off unless the independent final QC explicitly passes.
            if any(not v2_batches.current_film_qc(item.get('film') or {}) for item in batch['items']):
                verify_feishu()
                _set(db,key,status='质检')
                with bounded_gpu_wait():
                    batch=v2_batches.recheck_batch(db,batch_id)
            verify_feishu()
            if review_task_id is not None or colleague:
                if not batch['items'] or any(not v2_batches.current_film_qc(entry.get('film') or {}) for entry in batch['items']):
                    raise ValueError('指定看片任务尚未通过成片质检')
                return {'worked':True,'task':_set(db,key,status='已出片待看片',last_stage='质检',reason='成片已通过质检，等待看片')}
            if batch['status']!='已送收件目录': batch=v2_batches.handoff(db,batch_id)
            return {'worked':True,'task':_set(db,key,status='已送收件',reason='')}
        except Exception as exc:
            from v2_video import MaterialVerificationRequired
            current=db.execute('SELECT * FROM script_pipeline_tasks WHERE task_id=?',(key,)).fetchone()
            if not current: raise
            if current['status'] in ('已取消','已放弃'): return {'worked':True,'task':_task(current)}
            if isinstance(exc, MaterialVerificationRequired):
                return {'worked':True,'task':_set(db,key,status='待处理',reason=str(exc),material_waiting=1,
                                               material_review=int(review_task_id is not None))}
            if '审批' in str(exc) or '已变化' in str(exc):
                task=_set(db,key,status='已取消',reason=str(exc),retraction_pending=1 if current['batch_id'] else 0)
            else:
                message=str(exc) or type(exc).__name__
                if message.startswith(('配音待处理：','本地已核画面不足')):
                    return {'worked':True,'task':_set(db,key,status='待处理',reason=message)}
                transient=isinstance(exc,(OSError,TimeoutError,ConnectionError,subprocess.TimeoutExpired,ModuleNotFoundError)) or any(x in message.lower() for x in ('503','网络','连接','超时','显卡','gpu','服务暂不可用','模型不可用','database is locked','database is busy','timed out'))
                if transient:
                    count=current['transient_count']+1
                    delay=min(600,30*(2**min(count-1,4)))
                    next_at=(datetime.now(timezone.utc)+timedelta(seconds=delay)).isoformat()
                    task=_set(db,key,status='排队',attempts=task['attempts'],transient_count=count,next_at=next_at,reason=message)
                else:
                    attempts=current['attempts']
                    if attempts==task['attempts'] and task['status']=='排队': attempts+=1
                    task=_set(db,key,status='待处理' if attempts>=3 else '排队',attempts=attempts,next_at='',reason=message)
            return {'worked':True,'task':task}
