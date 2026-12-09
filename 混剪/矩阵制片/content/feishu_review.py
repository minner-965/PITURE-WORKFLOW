"""Durable, opt-in Feishu review synchronization. No credentials or SDK imports here.

Callbacks must be idempotent for the supplied operation_id. They own draft writes;
this module never changes approval records. Network calls happen outside SQL transactions.
"""
import hashlib
import json
import os
import re
import traceback
from pathlib import Path
import sqlite3
import time
import unicodedata
import uuid
from datetime import datetime, timezone


class ReviewBlocked(ValueError):
    """The approved copy cannot enter production and must return to review."""


ABANDON_HINT = '已按放弃处理，如需重写请改回退回并写修改意见'
_ABANDON_OPINIONS = (
    r'放弃(?:这篇(?:文案)?|这条(?:文案)?|这个主题)?',
    r'不采纳',
    r'(?:这篇|这条|这版|这个)(?:稿件|文案)?(?:不采纳|不用了?|不要了?)',
    r'(?:不用|不要|不采纳)(?:这篇|这条|这版|这个)(?:稿件|文案)?',
    r'(?:这个|该)?主题(?:不采纳|不要了?|不用了?)',
    r'不采纳(?:这个|该)主题',
)


def review_action(status, opinion):
    """Recognize explicit whole-draft rejection, without treating edit instructions as rejection."""
    if status != '退回' or not isinstance(opinion,str):
        return status
    text = unicodedata.normalize('NFKC',opinion)
    clauses = [p.strip() for p in re.split(r'[,。.!;\r\n]+',text) if p.strip()]
    verdict = re.compile(r'(?:请)?(?:'+'|'.join(_ABANDON_OPINIONS)+')')
    requests_edit = r'改写|重写|改成|改为|修改|替换|换成|删掉|去掉|补上|加上|缩短|调整|(?:标题|开头|结尾|正文|这一句|这句).{0,10}改'
    if any(verdict.fullmatch(clause) for clause in clauses) and not re.search(requests_edit,text):
        return '放弃'
    return status


def _dump(v): return json.dumps(v, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
def _hash(v): return hashlib.sha256(_dump(v).encode('utf8')).hexdigest()
def _content(payload): return {'title':payload.get('title',''), 'body':payload.get('body','')}
def _content_hash(payload): return _hash(_content(payload))
def _now(): return datetime.now(timezone.utc).isoformat()


def init(db):
    schema = '''
    CREATE TABLE IF NOT EXISTS feishu_review_jobs(
      draft_id TEXT PRIMARY KEY, ref_id TEXT NOT NULL, record_id TEXT,
      payload TEXT NOT NULL, local_hash TEXT NOT NULL, remote_hash TEXT,
      version INTEGER NOT NULL DEFAULT 1, state TEXT NOT NULL DEFAULT '待同步',
      remote_snapshot TEXT, error TEXT NOT NULL DEFAULT '', edit_until REAL NOT NULL DEFAULT 0,
      processed_action TEXT, create_token TEXT NOT NULL, updated_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS feishu_review_events(
      id INTEGER PRIMARY KEY AUTOINCREMENT, draft_id TEXT, kind TEXT NOT NULL,
      message TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS feishu_review_notice(kind TEXT PRIMARY KEY, message TEXT NOT NULL, at TEXT NOT NULL);
    '''
    for statement in schema.split(';'):
        if statement.strip(): db.execute(statement)


def _event(db, draft_id, kind, message=''):
    db.execute('INSERT INTO feishu_review_events(draft_id,kind,message,created_at) VALUES(?,?,?,?)',(draft_id,kind,message,_now()))


def enqueue(db,draft_id,payload,*,initial_local=None,commit=True):
    init(db)
    if not draft_id or not isinstance(payload,dict) or not payload.get('ref_id') or payload.get('id',draft_id)!=draft_id:
        raise ValueError('缺少稳定稿件 ID 或来源 ID')
    if not all(isinstance(payload.get(k),str) for k in ('title','body')): raise ValueError('标题和正文须为文本')
    if initial_local is not None and _content_hash(initial_local)!=_content_hash(payload): raise ValueError('初始稿件已变化')
    token=str(uuid.UUID(hashlib.sha256(('feishu-review:'+draft_id).encode()).hexdigest()[:32],version=4))
    old=db.execute('SELECT payload,record_id,state FROM feishu_review_jobs WHERE draft_id=?',(draft_id,)).fetchone()
    if old:
        if old[2] in ('待核对放弃','待回填放弃','已放弃') or json.loads(old[0])==payload:return False
        raise ValueError('已有同步任务，请先处理本地修改')
    db.execute('INSERT INTO feishu_review_jobs(draft_id,ref_id,payload,local_hash,create_token,updated_at) VALUES(?,?,?,?,?,?)',
               (draft_id,payload['ref_id'],_dump(payload),_content_hash(payload),token,_now()))
    _event(db,draft_id,'queued')
    if commit: db.commit()
    return True


def set_editing(db,draft_id,active=True,*,seconds=300):
    init(db)
    db.execute('UPDATE feishu_review_jobs SET edit_until=?,updated_at=? WHERE draft_id=?',
               (time.time()+seconds if active else 0,_now(),draft_id));db.commit()


def status(db):
    init(db)
    columns=['draft_id','ref_id','record_id','version','state','error','updated_at']
    return [dict(zip(columns,row)) for row in db.execute('SELECT '+','.join(columns)+' FROM feishu_review_jobs ORDER BY rowid')]


def notices(db):
    init(db)
    return [dict(kind=row[0], message=row[1], at=row[2]) for row in db.execute('SELECT kind,message,at FROM feishu_review_notice ORDER BY at')]


def abandonment_attention(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='feishu_review_jobs'").fetchone():
        return []
    return [dict(draft_id=ident,title=' '.join((json.loads(payload).get('title') or ident).split()),reason=reason)
            for ident,payload,reason in db.execute("""SELECT draft_id,payload,error FROM feishu_review_jobs
                WHERE state IN ('待核对放弃','待回填放弃','已放弃') AND error<>'' ORDER BY updated_at DESC""")]


def _field(payload,version):
    row = {'稿件编号':payload['id'], '标题':payload['title'], '口播正文':payload['body'],
            '类型':payload.get('source_type',''), '环节':payload.get('stage',''), '切入角度':payload.get('angle',''),
            '预计时长':str(payload.get('duration','')), '视频原文':payload.get('source_text',''),
            '原视频链接':payload.get('source_link',''), '系统检查提示':str(payload.get('warnings','')),
            '版本':str(version), '审核状态':'待审核', '审核意见':'', '制作进度':str(payload.get('progress','')), '失败原因':str(payload.get('failure','')), '抖音链接':str(payload.get('url','')), '最后同步时间':_now()}
    if payload.get('submission_source'):
        row['来源'] = payload['submission_source']
        if payload['submission_source']=='同事':
            checks = payload.get('submission_checks') or {}
            row['自动检查'] = '\n'.join(checks.get('warnings') or []) or '自动检查通过'
    return row


def _remote_content(record):
    fields=record.get('fields') or {}
    return {'title':fields.get('标题',''), 'body':fields.get('口播正文','')}


def _identity(record):
    who=record.get('last_modified_by') or ''
    if isinstance(who,dict):return str(who.get('id') or who.get('open_id') or who.get('user_id') or '')
    return str(who)


def _remote_at(record):
    value = record.get('last_modified_time')
    if value is None: raise ValueError('飞书审核缺少修改时间')
    try:
        number = float(value)
        if number > 1e11: number /= 1000
        return datetime.fromtimestamp(number, timezone.utc).isoformat()
    except (ValueError, TypeError, OverflowError, OSError) as error:
        raise ValueError('飞书审核时间无效') from error


def _guard_record(adapter,token,table,record):
    """Re-read immediately before editing fields; service has no conditional write."""
    fresh=adapter.get_record(token,table,record['record_id'])
    old_fields=record.get('fields') or {}; new_fields=fresh.get('fields') or {}
    keys=('稿件编号','标题','口播正文','类型','审核状态','审核意见','版本')
    unchanged=(all(old_fields.get(k)==new_fields.get(k) for k in keys)
               and record.get('last_modified_time')==fresh.get('last_modified_time')
               and _identity(record)==_identity(fresh))
    return unchanged,fresh


def _conflict(db,ident,record,reason):
    db.execute("UPDATE feishu_review_jobs SET state='冲突',remote_snapshot=?,error=?,updated_at=? WHERE draft_id=?",(_dump(record),reason,_now(),ident))
    _event(db,ident,'conflict',reason);db.commit()


def _write_abandonment(db,adapter,token,table,job,fields):
    outcome = json.loads(job['remote_snapshot'])['abandonment']
    projection = {'制作进度':'已放弃','失败原因':job['error']}
    if outcome.get('interpreted'):
        projection['系统检查提示'] = ABANDON_HINT
    if any(str(fields.get(key) or '') != value for key,value in projection.items()):
        projection['最后同步时间'] = _now()
        adapter.update_record(token,table,job['record_id'],projection)
    db.execute("UPDATE feishu_review_jobs SET state='已放弃',remote_snapshot=NULL,updated_at=? WHERE draft_id=?",(_now(),job['draft_id']))
    db.commit()


def _record_abandonment(db,job,decision,outcome):
    ident=job['draft_id']
    frozen=outcome.get('frozen') and not outcome.get('withdrawn')
    failure=('已提交发布，结果待核对，需人工处理' if frozen else
             '已发布，需人工处理' if outcome.get('published') else '')
    snapshot=_dump({'abandonment':decision})
    state='待核对放弃' if frozen else '待回填放弃'
    db.execute('UPDATE feishu_review_jobs SET state=?,remote_snapshot=?,processed_action=?,error=?,updated_at=? WHERE draft_id=?',
               (state,snapshot,decision['operation'],failure,_now(),ident))
    audit = {key:decision[key] for key in ('reviewer','at','reason')}
    _event(db,ident,'abandon_pending' if frozen else 'abandoned',_dump({**audit,'failure':failure}))
    notice_key='abandon_attention:'+ident
    if failure:
        title=' '.join(str(json.loads(job['payload']).get('title') or ident).split())
        db.execute('INSERT OR REPLACE INTO feishu_review_notice VALUES(?,?,?)',
                   (notice_key,f'飞书放弃《{title}》：{failure}',_now()))
    else:
        db.execute('DELETE FROM feishu_review_notice WHERE kind=?',(notice_key,))
    db.commit()
    job.update(state=state,remote_snapshot=snapshot,error=failure)


def _sync_abandonments(db, adapter, token, table, records, jobs, callbacks, allow, context, sensitive, *, isolate_errors):
    byid = {record['record_id']:record for record in records if record.get('record_id')}
    for job in jobs:
        record_id = job['record_id']
        if not record_id or record_id in byid or job['state'] in ('已删除','已放弃'):
            continue
        try:
            rec = adapter.get_record(token,table,record_id)
        except Exception as error:
            if getattr(error,'kind',None)!='not_found':
                raise
            continue
        if rec and rec.get('record_id')==record_id:
            byid[record_id] = rec
    bindings = {}
    for record in byid.values():
        ident = (record.get('fields') or {}).get('稿件编号')
        if isinstance(ident, str) and ident:
            bindings.setdefault(ident, []).append(record)
    jobs_by_id = {job['draft_id']:job for job in jobs}
    candidates = {ident for ident, rows in bindings.items()
                  if any(review_action((row.get('fields') or {}).get('审核状态'),
                                       (row.get('fields') or {}).get('审核意见')) == '放弃' for row in rows)}
    candidates.update(job['draft_id'] for job in jobs
                      if job['state'] in ('待核对放弃','待回填放弃'))
    found = []
    ignored = []
    problems = []
    first_error = None
    for ident in sorted(candidates):
        context.update(draft_id=ident, phase='核对飞书放弃')
        job = jobs_by_id.get(ident)
        linked = job['record_id'] if job else None
        rows = bindings.get(ident, [])
        rec = byid.get(linked) if linked else (rows[0] if len(rows) == 1 else None)
        if rec is None or (rec.get('fields') or {}).get('稿件编号') != ident:
            problems.append(dict(draft_id=ident, reason='飞书放弃行身份不唯一或与本地关联不一致'))
            continue
        fields = rec.get('fields') or {}
        action = fields.get('审核状态')
        opinion = fields.get('审核意见') or ''
        title = ' '.join(str(fields.get('标题') or ident).split())
        result = dict(draft_id=ident, record_id=rec['record_id'], title=title, review_status=action)
        try:
            if job and job['state']=='已放弃':
                found.append({**result, 'result':'已放弃'})
                continue
            if job and job['state'] in ('待核对放弃','待回填放弃'):
                decision = json.loads(job['remote_snapshot'])['abandonment']
            else:
                if review_action(action,opinion) != '放弃':
                    problems.append({**result, 'reason':'已关联的飞书行未显示放弃'})
                    continue
                reviewer = _identity(rec)
                colleague = job and json.loads(job['payload']).get('submission_source')=='同事'
                author = json.loads(job['payload']).get('submitter_id','') if colleague else ''
                if colleague and (not reviewer or reviewer not in allow or reviewer==author):
                    from feishu_submissions import reset_unauthorized
                    reset_unauthorized(db,adapter,token,table,rec,job,
                        '投稿人不能审核自己的稿件' if reviewer==author else '飞书修改人不在审核名单')
                    found.append({**result,'result':'无效审核已退回待审核'})
                    continue
                if not reviewer or (allow and reviewer not in allow):
                    reason = '飞书未提供审核人身份' if not reviewer else '飞书修改人不在允许名单'
                    if job:
                        with db:
                            db.execute('UPDATE feishu_review_jobs SET error=?,updated_at=? WHERE draft_id=?',
                                       (reason,_now(),ident))
                    problems.append({**result, 'reason':reason})
                    continue
                same,_ = _guard_record(adapter,token,table,rec)
                if not same:
                    problems.append({**result, 'reason':'飞书放弃行刚刚修改，等待重新回读'})
                    continue
                at = _remote_at(rec)
                reason = opinion.strip() if isinstance(opinion,str) and opinion.strip() else '飞书放弃'
                operation = _hash(['abandon',ident,rec['record_id'],reviewer,at,action,reason])
                decision = dict(reviewer=reviewer,at=at,reason=reason,operation=operation,interpreted=action=='退回')
                if not linked:
                    local = callbacks.get('unlinked', lambda ident: None)(ident) if not job else callbacks['local'](ident)
                    if not local:
                        ignored.append({**result, 'result':'无对应本地稿件'})
                        continue
                    if not job:
                        enqueue(db,ident,local)
                        job = dict(draft_id=ident, payload=_dump(local), state='待同步')
                    with db:
                        db.execute('UPDATE feishu_review_jobs SET record_id=?,updated_at=? WHERE draft_id=?',
                                   (rec['record_id'],_now(),ident))
                    job['record_id'] = rec['record_id']
            if job['state']!='待回填放弃':
                local = callbacks['local'](ident)
                context['phase'] = '撤回本地稿件及生产任务'
                outcome = callbacks['withdraw'](ident,decision['reason'],decision['reviewer'],decision['at'],local,
                                                 operation_id=decision['operation'])
                if job['state']=='待核对放弃' and outcome.get('frozen') and not outcome.get('withdrawn'):
                    found.append({**result, 'result':'待核对放弃'})
                    continue
                _record_abandonment(db,job,decision,outcome)
            if job['state']=='待回填放弃':
                context['phase'] = '回填放弃结果'
                _write_abandonment(db,adapter,token,table,job,fields)
                job['state'] = '已放弃'
            found.append({**result, 'result':job['state']})
        except Exception as error:
            db.rollback()
            if first_error is None:
                first_error = (error, context.copy())
            diagnostic = _safe_diagnostic(error, tuple(sensitive)+(token,table))
            problems.append({**result, 'reason':diagnostic})
    with db:
        if problems:
            message = f"飞书放弃核对 {len(problems)} 条待处理。{problems[0]['reason']}"
            previous = db.execute("SELECT message FROM feishu_review_notice WHERE kind='abandon_sync'").fetchone()
            if not previous or previous[0]!=message:
                db.execute("INSERT OR REPLACE INTO feishu_review_notice VALUES('abandon_sync',?,?)",(message,_now()))
        else:
            db.execute("DELETE FROM feishu_review_notice WHERE kind='abandon_sync'")
    if first_error and not isolate_errors:
        error, failure_context = first_error
        context.update(failure_context)
        raise error
    return dict(remote_rows=len(records), linked_jobs=len(jobs), matched=found, unlinked=ignored, problems=problems)


def _sync_impl(db,adapter,config,callbacks,context,sensitive=()):

    """One resumable pass. callbacks.local(id), approve/rewrite(..., operation_id=...).

    A remote create uses a stable UUIDv4 idempotency token. The callbacks must
    persist operation_id themselves so a crash after callback cannot duplicate it.
    """
    init(db)
    if not config.get('enabled'): return {'disabled':True}
    token=config['app_token'];table=config['table_id'];allow=set(config.get('reviewers') or [])
    context['phase']='读取飞书记录'
    records=adapter.list_records(token,table)
    if not isinstance(records,list):raise ValueError('飞书记录格式错误')
    def science(record):
        fields = record.get('fields') or {}
        return '公众号科普' in (fields.get('类型'), fields.get('片子类型'))

    if config.get('submissions') and not config.get('abandonments_only'):
        warning = '科普不走飞书审核'
        for record in records:
            if science(record) and (record.get('fields') or {}).get('自动检查') != warning:
                same, _ = _guard_record(adapter, token, table, record)
                if same:
                    adapter.update_record(token, table, record['record_id'], {'自动检查':warning})
    records=[record for record in records if not science(record)]
    byid={r['record_id']:r for r in records if r.get('record_id')}
    bydraft={}
    for r in records:
        ident=(r.get('fields') or {}).get('稿件编号')
        if ident:bydraft.setdefault(ident,[]).append(r)
    cols=['draft_id','ref_id','record_id','payload','local_hash','remote_hash','version','state','remote_snapshot','error','edit_until','processed_action','create_token']
    context['phase']='读取本地同步队列'
    jobs=[dict(zip(cols,r)) for r in db.execute('SELECT '+','.join(cols)+' FROM feishu_review_jobs ORDER BY rowid')]
    jobs=[j for j in jobs if json.loads(j['payload']).get('source_type') != '公众号科普']
    abandonment = _sync_abandonments(db,adapter,token,table,records,jobs,callbacks,allow,context,sensitive,
                                      isolate_errors=config.get('abandonments_only',False))
    if config.get('abandonments_only'):
        return {'disabled':False,'jobs':status(db),'abandonment':abandonment}
    stopped = {item['draft_id'] for key in ('matched','problems') for item in abandonment[key]}
    submissions_skipped = set()
    if config.get('submissions'):
        from feishu_submissions import reconcile
        context['phase']='读取同事投稿并自动检查'
        ignored_rows = {job['record_id'] for job in jobs if job['draft_id'] in stopped}
        submissions_skipped = reconcile(db,adapter,token,table,
                                        [rec for rec in records if rec.get('record_id') not in ignored_rows],callbacks,allow)
    for job in jobs:
        ident=job['draft_id']
        if ident in stopped or ident in submissions_skipped:continue
        stored = json.loads(job['payload'])
        colleague = stored.get('submission_source')=='同事'
        if config.get('submissions_only') and not colleague:continue
        if job['state'] in ('已删除','已放弃'):continue
        if colleague and job['state'] in ('待自动检查','投稿重复退回'):continue
        paused = job['state'] in ('冲突','待处理') or job['edit_until']>time.time()
        if paused and not job['record_id']:continue
        context.update(draft_id=ident,phase='读取本地稿件')
        local=callbacks['local'](ident)
        if not local and not job['record_id']:
            db.execute("UPDATE feishu_review_jobs SET state='待处理',error=?,updated_at=? WHERE draft_id=?",('本地稿件不存在',_now(),ident));db.commit();continue
        payload=json.loads(job['payload']); payload['id']=ident
        local_changed=bool(local and _content_hash(local)!=job['local_hash'])
        for key in ('progress','failure','url'):
            if local and key in local: payload[key] = local[key]
        if not job['record_id'] and (local.get('published') or local.get('status') in ('已通过','已驳回')):
            db.execute("UPDATE feishu_review_jobs SET state=?,error='',updated_at=? WHERE draft_id=?",('已发布' if local.get('published') else '本地已审核',_now(),ident));db.commit();continue
        if not job['record_id']:
            context['phase']='创建飞书待审行'
            existing=bydraft.get(ident,[])
            if len(existing)>1:
                db.execute("UPDATE feishu_review_jobs SET state='冲突',error=?,updated_at=? WHERE draft_id=?",('飞书存在多个相同稿件ID',_now(),ident));db.commit();continue
            if local_changed:
                payload.update(_content(local));job['local_hash']=_content_hash(local)
            rec=existing[0] if existing else adapter.create_record(token,table,_field(payload,job['version']),client_token=job['create_token'])
            record_id=rec.get('record_id')
            if existing and _content_hash(_remote_content(rec)) != _content_hash(payload):
                db.execute("UPDATE feishu_review_jobs SET record_id=?,state='冲突',remote_snapshot=?,error=?,updated_at=? WHERE draft_id=?",(record_id,_dump(rec),'恢复创建时发现飞书内容已修改',_now(),ident));db.commit();continue
            if not record_id:raise ValueError('飞书创建未返回记录 ID')
            db.execute("UPDATE feishu_review_jobs SET record_id=?,payload=?,local_hash=?,remote_hash=?,state='待审核',updated_at=? WHERE draft_id=?",(record_id,_dump(payload),job['local_hash'],_content_hash(payload),_now(),ident));_event(db,ident,'created',record_id);db.commit();continue
        context['phase']='核对飞书稿件状态'
        rec=byid.get(job['record_id'])
        if rec is None:
            try:
                rec=adapter.get_record(token,table,job['record_id'])
            except Exception as error:
                if getattr(error,'kind',None)!='not_found':
                    raise
        if rec is None:
            if paused:continue
            db.execute("UPDATE feishu_review_jobs SET state='已删除',error=?,updated_at=? WHERE draft_id=?",('飞书记录已删除，不自动重建',_now(),ident));_event(db,ident,'tombstone');db.commit();continue
        fields=rec.get('fields') or {}; remote=_remote_content(rec)
        owner=fields.get('出片电脑')
        machine=(os.environ.get('MIXCUT_WORKSTATION_NAME') or os.environ.get('COMPUTERNAME') or '').strip()
        if isinstance(owner,str) and owner.strip() and owner.strip().casefold()!=machine.casefold() and fields.get('审核状态')!='放弃':
            continue
        action=fields.get('审核状态','待审核'); reviewer=_identity(rec)
        opinion=fields.get('审核意见') or ''
        if review_action(action,opinion)=='放弃':
            continue
        if colleague and action in ('通过','退回') and job['state'] not in ('已通过','待推送重写','待推送本地'):
            author = stored.get('submitter_id','')
            if not reviewer or reviewer not in allow or reviewer==author:
                from feishu_submissions import reset_unauthorized
                reset_unauthorized(db,adapter,token,table,rec,job,
                                   '投稿人不能审核自己的稿件' if reviewer==author else '飞书修改人不在审核名单')
                continue
        if paused:continue
        if not local:
            db.execute("UPDATE feishu_review_jobs SET state='待处理',error=?,updated_at=? WHERE draft_id=?",('本地稿件不存在',_now(),ident));db.commit();continue
        if local.get('published'):
            context['phase']='回填发布进度'
            projection={'制作进度':str(local.get('progress','已发布')), '失败原因':str(local.get('failure','')), '抖音链接':str(local.get('url',''))}
            if any(str(fields.get(k,'') or '') != value for k,value in projection.items()):
                projection['最后同步时间']=_now();adapter.update_record(token,table,job['record_id'],projection)
            db.execute("UPDATE feishu_review_jobs SET state='已发布',updated_at=? WHERE draft_id=?",(_now(),ident));db.commit();continue
        if not all(isinstance(remote[k],str) for k in ('title','body')):raise ValueError('飞书标题或正文格式无效')
        remote_changed=_content_hash(remote)!=job['remote_hash']
        op=_hash([ident,job['record_id'],job['version'],remote,action,reviewer,rec.get('last_modified_time')])
        if job['state'] in ('待推送重写','待推送本地'):
            context['phase']='重试写回飞书稿件'
            # An update may have succeeded even if the client timed out before recording it.
            if _content_hash(remote)==_content_hash(payload) and fields.get('审核状态')=='待审核' and str(fields.get('版本'))==str(job['version']):
                db.execute("UPDATE feishu_review_jobs SET remote_hash=?,state='待审核',updated_at=? WHERE draft_id=?",(_content_hash(payload),_now(),ident));db.commit();continue
            observed = json.loads(job['remote_snapshot']) if job['remote_snapshot'] else None
            keys = ('标题','口播正文','审核状态','审核意见','版本')
            snapshot_changed = observed and any(fields.get(k)!=(observed.get('fields') or {}).get(k) for k in keys)
            if local_changed or remote_changed or snapshot_changed:
                db.execute("UPDATE feishu_review_jobs SET state='冲突',remote_snapshot=?,error=?,updated_at=? WHERE draft_id=?",(_dump(rec),'重写待推送期间稿件发生修改',_now(),ident));db.commit();continue
            same,fresh=_guard_record(adapter,token,table,rec)
            if not same:
                _conflict(db,ident,fresh,'重写待推送时飞书记录发生变化');continue
            adapter.update_record(token,table,job['record_id'],_field(payload,job['version']))
            db.execute("UPDATE feishu_review_jobs SET remote_hash=?,state='待审核',remote_snapshot=NULL,updated_at=? WHERE draft_id=?",(_content_hash(payload),_now(),ident));db.commit();continue
        if local_changed and remote_changed and _content_hash(local)==_content_hash(remote) and (fields.get('审核状态') or '待审核')=='待审核':
            payload.update(_content(local))
            remote_version=fields.get('版本')
            version=int(remote_version) if str(remote_version).isdigit() else job['version']+1
            db.execute("UPDATE feishu_review_jobs SET payload=?,local_hash=?,remote_hash=?,version=?,state='待审核',updated_at=? WHERE draft_id=?",(_dump(payload),_content_hash(local),_content_hash(remote),version,_now(),ident));db.commit();continue
        prior_status = (json.loads(job['payload'])).get('status')
        local_reviewed = prior_status and local.get('status') and prior_status != local['status']
        replay = local.get('operation_id') == op
        if not replay and (local_changed or local_reviewed) and (remote_changed or action in ('通过','退回')):
            db.execute("UPDATE feishu_review_jobs SET state='冲突',remote_snapshot=?,error=?,updated_at=? WHERE draft_id=?",(_dump(rec),'本地与飞书均已修改',_now(),ident));_event(db,ident,'conflict');db.commit();continue
        if job['state'] in ('已通过','通过后有改动'):
            if action=='待审核':
                db.execute("UPDATE feishu_review_jobs SET state='待重新审核',processed_action=NULL,error='',updated_at=? WHERE draft_id=?",(_now(),ident));db.commit()
                continue
            if remote_changed or action!='通过' or job['state']=='通过后有改动':
                if job['state']!='通过后有改动':
                    db.execute("UPDATE feishu_review_jobs SET state='通过后有改动',remote_snapshot=?,error=?,updated_at=? WHERE draft_id=?",(_dump(rec),'通过后有改动，请先设为待审核再通过',_now(),ident));_event(db,ident,'approved_changed');db.commit()
                continue
            if colleague and not fields.get('出片电脑'):
                continue
            projection={'制作进度':str(local.get('progress','')), '失败原因':str(local.get('failure','')), '抖音链接':str(local.get('url',''))}
            if any(str(fields.get(k,'') or '') != value for k,value in projection.items()):
                context['phase']='回填制作进度'
                projection['最后同步时间']=_now();adapter.update_record(token,table,job['record_id'],projection)
                _event(db,ident,'progress_updated');db.commit()
            continue
        if action=='退回' and not str(fields.get('审核意见') or '').strip():
            if job['error']!='请补上审核意见':
                same,fresh=_guard_record(adapter,token,table,rec)
                if not same:
                    _conflict(db,ident,fresh,'写入审核意见提醒前飞书记录发生变化');continue
                adapter.update_record(token,table,job['record_id'],{'系统检查提示':'请补上审核意见','最后同步时间':_now()})
                db.execute("UPDATE feishu_review_jobs SET error=?,updated_at=? WHERE draft_id=?",('请补上审核意见',_now(),ident));db.commit()
            continue
        if action in ('通过','退回') and not reviewer:
            db.execute("UPDATE feishu_review_jobs SET error=?,updated_at=? WHERE draft_id=?",('飞书未提供审核人身份',_now(),ident));db.commit();continue
        if action in ('通过','退回') and allow and reviewer not in allow:
            db.execute("UPDATE feishu_review_jobs SET error=?,updated_at=? WHERE draft_id=?",('飞书修改人不在允许名单',_now(),ident));db.commit();continue
        if local_reviewed and not local_changed and action=='待审核' and local.get('status')=='已通过':
            payload['status']='已通过'
            same,fresh=_guard_record(adapter,token,table,rec)
            if not same:
                _conflict(db,ident,fresh,'更新本地审批状态前飞书记录发生变化');continue
            adapter.update_record(token,table,job['record_id'],{'审核状态':'通过','制作进度':local.get('progress',''),'最后同步时间':_now()})
            db.execute("UPDATE feishu_review_jobs SET payload=?,state='已通过',error='',updated_at=? WHERE draft_id=?",(_dump(payload),_now(),ident));db.commit();continue
        if local_changed and not replay:
            context['phase']='同步本地修改'
            payload.update(_content(local));ver=job['version']+1
            same,fresh=_guard_record(adapter,token,table,rec)
            if not same:
                _conflict(db,ident,fresh,'推送本地稿件前飞书记录发生变化');continue
            adapter.update_record(token,table,job['record_id'],_field(payload,ver))
            db.execute("UPDATE feishu_review_jobs SET payload=?,local_hash=?,remote_hash=?,version=?,state='待审核',processed_action=NULL,updated_at=? WHERE draft_id=?",(_dump(payload),_content_hash(local),_content_hash(local),ver,_now(),ident));_event(db,ident,'local_updated');db.commit();continue
        if action in ('通过','退回'):
            if op==job['processed_action']:continue
            context['phase']='核对审批操作'
            same,fresh=_guard_record(adapter,token,table,rec)
            if not same:
                _conflict(db,ident,fresh,'取回审核结果前飞书记录发生变化');continue
            if action=='通过':
                context['phase']='应用飞书审批'
                try:
                    approved = callbacks['approve'](ident,remote['title'],remote['body'],reviewer,_remote_at(rec),local,operation_id=op)
                except ReviewBlocked as error:
                    same,fresh=_guard_record(adapter,token,table,rec)
                    if not same:
                        _conflict(db,ident,fresh,'退回待审核前飞书记录发生变化');continue
                    adapter.update_record(token,table,job['record_id'],{'审核状态':'待审核','系统检查提示':str(error),'最后同步时间':_now()})
                    db.execute("UPDATE feishu_review_jobs SET state='待审核',error=?,updated_at=? WHERE draft_id=?",(str(error),_now(),ident));db.commit();continue
                payload.update(remote)
                payload['status'] = '已通过'
                version = job['version'] + int(remote_changed)
                db.execute("UPDATE feishu_review_jobs SET payload=?,local_hash=?,remote_hash=?,version=?,state='已通过',processed_action=?,error='',updated_at=? WHERE draft_id=?",(_dump(payload),_content_hash(remote),_content_hash(remote),version,op,_now(),ident));_event(db,ident,'approved',_dump({'reviewer':reviewer,'at':_remote_at(rec),'remote_time':rec.get('last_modified_time')}));db.commit()
                if not colleague or fields.get('出片电脑'):
                    notes = approved or {}
                    adapter.update_record(token,table,job['record_id'],{'制作进度':notes.get('progress','等待出片'),'失败原因':'',
                                          '系统检查提示':notes.get('warnings',''),'版本':str(version),'最后同步时间':_now()})
            elif action=='退回':
                context['phase']='执行退回重写'
                _remote_at(rec)
                opinion=fields.get('审核意见') or ''
                if not isinstance(opinion,str) or not opinion.strip():
                    if job['error']!='请补上审核意见':
                        db.execute("UPDATE feishu_review_jobs SET error=?,updated_at=? WHERE draft_id=?",('请补上审核意见',_now(),ident));db.commit()
                    continue
                from writing_model import WritingWaitError
                try:
                    updated=callbacks['rewrite'](ident,opinion,local,operation_id=op)
                except WritingWaitError as error:
                    db.execute("UPDATE feishu_review_jobs SET error=?,updated_at=? WHERE draft_id=?",(str(error),_now(),ident));db.commit();continue
                if not isinstance(updated,dict) or not all(isinstance(updated.get(k),str) for k in ('title','body')):raise ValueError('重写未返回完整稿件')
                payload.update(updated);payload['id']=ident;payload['ref_id']=job['ref_id'];ver=job['version']+1
                # Persist before network so an interrupted retry never runs rewrite twice.
                db.execute("UPDATE feishu_review_jobs SET payload=?,local_hash=?,remote_hash=?,version=?,state='待推送重写',processed_action=?,remote_snapshot=?,error='',updated_at=? WHERE draft_id=?",(_dump(payload),_content_hash(payload),_content_hash(remote),ver,op,_dump(rec),_now(),ident));_event(db,ident,'rewritten',_dump({'reviewer':reviewer,'at':_remote_at(rec),'remote_time':rec.get('last_modified_time')}));db.commit()
                context['phase']='写回退回重写结果'
                same,fresh=_guard_record(adapter,token,table,rec)
                if not same:
                    _conflict(db,ident,fresh,'推送重写前飞书记录发生变化');continue
                adapter.update_record(token,table,job['record_id'],_field(payload,ver))
                db.execute("UPDATE feishu_review_jobs SET remote_hash=?,state='待审核',remote_snapshot=NULL,updated_at=? WHERE draft_id=?",(_content_hash(payload),_now(),ident));db.commit()
        elif not remote_changed and not local_changed:
            context['phase']='回填制作进度'
            projection={'制作进度':str(local.get('progress','')), '失败原因':str(local.get('failure','')), '抖音链接':str(local.get('url',''))}
            if any(str(fields.get(k,'') or '') != value for k,value in projection.items()):
                projection['最后同步时间']=_now()
                adapter.update_record(token,table,job['record_id'],projection)
                _event(db,ident,'progress_updated');db.commit()
    return {'disabled':False,'jobs':status(db),'abandonment':abandonment}


def _safe_diagnostic(error, sensitive=()):
    """Exception class, redacted message and source positions; never locals or source lines."""
    message=str(error).replace('\r',' ').replace('\n',' ')
    values=[str(x) for x in sensitive if x and len(str(x))>=4]
    values.extend(value for key,value in os.environ.items()
                  if re.search(r'(?:secret|token|password|cookie|api.?key|authorization)',key,re.I) and len(value)>=4)
    for value in sorted(set(values),key=len,reverse=True):message=message.replace(value,'[已隐藏]')
    message=re.sub(r'(?i)(bearer\s+)[A-Za-z0-9._~+/-]+=*',r'\1[已隐藏]',message)
    message=re.sub(r'(?i)((?:set-)?cookie[\"\']?\s*[:=]\s*)[^\r\n]+',r'\1[已隐藏]',message)
    message=re.sub(r'(?i)((?:app[_-]?secret|secret|token|(?:tenant|user|refresh|access)[_-]?token|api[_-]?key|authorization|password)[\"\']?\s*[:=]\s*)[\"\'][^\"\']*[\"\']',r'\1[已隐藏]',message)
    message=re.sub(r'(?i)((?:app[_-]?secret|secret|token|(?:tenant|user|refresh|access)[_-]?token|api[_-]?key|authorization|cookie|password)[\"\']?\s*[:=]\s*[\"\']?)[^\s,;\"\'}&]+',r'\1[已隐藏]',message)
    message=re.sub(r'(?i)([?&](?:token|secret|key|access_token|app_secret)=)[^&\s]+',r'\1[已隐藏]',message)
    message=message[:600] or '无异常说明'
    kind=re.sub(r'[^A-Za-z0-9_.]','',type(error).__name__)[:80] or 'Exception'
    places=[]
    for frame in traceback.extract_tb(error.__traceback__)[-8:]:
        file=re.sub(r'[^A-Za-z0-9_.-]','',Path(frame.filename).name)[:80]
        function=re.sub(r'[^A-Za-z0-9_<>]','',frame.name)[:80]
        places.append(f'{file}:{function}:{frame.lineno}')
    return f'{kind}: {message}' + (' ['+' ← '.join(places)+']' if places else '')


def sync(db,adapter,config,callbacks,*,sensitive=()):
    context={'phase':'初始化飞书同步','draft_id':None}
    try:
        result = _sync_impl(db,adapter,config,callbacks,context,sensitive)
        if not result.get('disabled'):
            db.execute("DELETE FROM feishu_review_notice WHERE kind='auth'");db.commit()
        return result
    except Exception as error:
        kind = getattr(error, 'kind', 'other')
        secrets=tuple(sensitive)+(config.get('app_token',''),config.get('table_id',''))
        diagnostic=_safe_diagnostic(error,secrets)
        message=f"{context['phase']}失败：{diagnostic}"
        old = db.execute('SELECT message FROM feishu_review_notice WHERE kind=?',(kind,)).fetchone()
        if kind != 'auth' or not old or old[0] != message:
            _event(db,context['draft_id'],'sync_'+kind,message)
            db.execute('INSERT OR REPLACE INTO feishu_review_notice(kind,message,at) VALUES(?,?,?)',(kind,message,_now()))
            db.commit()
        raise


def resolve(db,draft_id,choice,callbacks):
    init(db)
    row=db.execute('SELECT payload,remote_snapshot,state FROM feishu_review_jobs WHERE draft_id=?',(draft_id,)).fetchone()
    if not row or row[2]!='冲突' or not row[1]:raise ValueError('没有待处理的双向编辑冲突')
    payload=json.loads(row[0]); remote=_remote_content(json.loads(row[1])); local=callbacks['local'](draft_id)
    if choice=='remote':
        op=_hash(['resolve',draft_id,remote,json.loads(row[1]).get('last_modified_time')])
        callbacks['resolve_remote'](draft_id,remote['title'],remote['body'],local,operation_id=op)
        payload.update(remote);db.execute("UPDATE feishu_review_jobs SET payload=?,local_hash=?,remote_hash=?,state='待审核',remote_snapshot=NULL,error='',updated_at=? WHERE draft_id=?",(_dump(payload),_content_hash(remote),_content_hash(remote),_now(),draft_id))
    elif choice=='local':
        payload.update(local)
        db.execute("UPDATE feishu_review_jobs SET payload=?,local_hash=?,remote_hash=?,version=version+1,state='待推送本地',error='',updated_at=? WHERE draft_id=?",(_dump(payload),_content_hash(local),_content_hash(remote),_now(),draft_id))
    else:raise ValueError('请选择 local 或 remote')
    _event(db,draft_id,'resolved',choice);db.commit()
