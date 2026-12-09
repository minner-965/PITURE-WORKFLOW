"""MixCut content binding for the opt-in Feishu review state machine."""
import json
import hashlib
import os
from contextlib import closing
from pathlib import Path
import re
import sqlite3

from crossborder import warnings as wording_warnings
import feishu_review as review
import script_pipeline as pipeline
from store import DATA, NATIVE, dump, load_ref, policy_key, production_voice, save_ref, settings
import v2_batches


DEFAULTS = dict(enabled=False, app_id='', table_url='', reviewer_ids=[], submitter_name='', submitter_id='', feishu_claim_directory='')
FIELDS = ['稿件编号','标题','口播正文','类型','环节','切入角度','预计时长','视频原文','原视频链接','出片电脑',
          '系统检查提示','版本','审核状态','审核意见','制作进度','失败原因','抖音链接','最后同步时间']
TABLE_FIELDS = [dict(field_name=name,type=1) if name!='审核状态' else
                dict(field_name=name,type=3,compatible_types=(1,3),options=['待审核','通过','退回','放弃']) for name in FIELDS]
SUBMISSION_FIELDS = [
    dict(field_name='来源',type=3,options=['MixCut','同事']),
    dict(field_name='投稿人',type=1003),
    dict(field_name='实际投稿人',type=11),
    dict(field_name='自动检查',type=1),
]


def config(db):
    db.execute('CREATE TABLE IF NOT EXISTS feishu_review_settings(id INTEGER PRIMARY KEY CHECK(id=1), data TEXT NOT NULL)')
    row = db.execute('SELECT data FROM feishu_review_settings WHERE id=1').fetchone()
    return {**DEFAULTS, **(json.loads(row[0]) if row else {})}


def save_config(db, request, has_secret):
    from feishu_adapter import parse_table_url
    cfg = dict(enabled=request.get('enabled') is True, app_id=str(request.get('app_id') or '').strip(),
               table_url=str(request.get('table_url') or '').strip())
    before = config(db)
    for key in ('submitter_name','submitter_id','feishu_claim_directory'):
        cfg[key] = str(request.get(key, before.get(key,'')) or '').strip()
    if cfg['submitter_id'] and not re.fullmatch(r'ou_[A-Za-z0-9_-]+',cfg['submitter_id']):
        raise ValueError('投稿人 Open ID 格式无效')
    if cfg['feishu_claim_directory'] and not cfg['feishu_claim_directory'].startswith('\\\\'):
        raise ValueError('飞书认领目录须为共享 UNC 路径')
    ids = request.get('reviewer_ids') or []
    if isinstance(ids, str):
        ids = re.split(r'[\s,，、]+', ids.strip())
    if not isinstance(ids, list) or any(not isinstance(x, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', x) for x in ids):
        raise ValueError('审核人请填写飞书用户 Open ID，可留空')
    cfg['reviewer_ids'] = list(dict.fromkeys(ids))
    target = parse_table_url(cfg['table_url']) if cfg['table_url'] else None
    if cfg['enabled'] and (not cfg['app_id'] or not has_secret or not cfg['table_url']):
        raise ValueError('请先填好 App ID、App Secret 和多维表格链接')
    before = config(db)
    if before['table_url'] and target != parse_table_url(before['table_url']):
        if any(item.get('record_id') for item in review.status(db)):
            raise ValueError('现有审核稿已关联原表。请保留原表链接，避免把同一稿送进另一张表')
    with db:
        db.execute('INSERT INTO feishu_review_settings VALUES(1,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data', (dump(cfg),))
    return cfg


def compose_status(db):
    cfg = config(db)
    jobs = review.status(db)
    conflicts = []
    for item in jobs:
        if item['state'] != '冲突':
            continue
        ident = item['draft_id']
        raw = db.execute('SELECT remote_snapshot FROM feishu_review_jobs WHERE draft_id=?',(ident,)).fetchone()
        remote = (json.loads(raw[0]).get('fields') or {}) if raw and raw[0] else {}
        _,draft = saved_variant(db,ident)
        local = raw_text(draft) if draft else {}
        conflicts.append(dict(ref_id=item['ref_id'],variant_id=ident,message=item.get('error') or '两边都有修改',
                              local_title=local.get('title',''),local_body=local.get('body',''),
                              remote_title=remote.get('标题',''),remote_body=remote.get('口播正文','')))
    problems = [item for item in jobs if item.get('error')]
    notice = db.execute('SELECT message FROM feishu_review_notice ORDER BY at DESC LIMIT 1').fetchone()
    message = (notice[0] if notice else f'已登记 {len(jobs)} 篇，冲突 {len(conflicts)} 篇，需关注 {len(problems)} 篇') if cfg['enabled'] else '飞书审稿已关闭'
    return dict(settings=cfg, jobs=jobs, conflicts=conflicts, issues=problems, notices=review.notices(db), message=message)


def decorate(db, ref):
    if not ref:
        return
    exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='feishu_review_jobs'").fetchone()
    if not exists:
        return
    jobs = {r[0]:r[1:] for r in db.execute('SELECT draft_id,state,error FROM feishu_review_jobs WHERE ref_id=?',(ref['id'],))}
    for draft in (ref.get('v2') or {}).get('variants', []):
        if draft['id'] in jobs:
            state, error = jobs[draft['id']]
            draft['feishu_status'] = '飞书审核中' if state in ('待审核','待同步','待推送重写','待推送本地','待重新审核') else state
            draft['feishu_message'] = error


def has_linked_variants(db, ref_id):
    exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='feishu_review_jobs'").fetchone()
    return bool(exists and db.execute('SELECT 1 FROM feishu_review_jobs WHERE ref_id=? LIMIT 1',(ref_id,)).fetchone())


def raw_text(draft):
    return {'title':'\n'.join(draft.get('title_lines') or []), 'body':'\n'.join(draft.get('lines') or [])}


def native_state(approval, batch):
    native = Path(os.environ.get('MIXCUT_CONTENT_NATIVE_DB') or NATIVE/'mixcut.db')
    if not native.is_file() or not (approval or batch):
        return []
    with closing(sqlite3.connect(native.resolve().as_uri()+'?mode=ro', uri=True, timeout=5)) as conn:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='PublishTasks'").fetchone():
            return []
        return conn.execute('SELECT Platform,Status,COALESCE(PostUrl,\'\'),COALESCE(Error,\'\') FROM PublishTasks WHERE (?<>\'\' AND SourceApprovalId=?) OR (?<>\'\' AND BatchKey=?)',
                            (approval,approval,batch,batch)).fetchall()


def production_status(db, ref_id, draft_id, approval):
    local = db.execute('SELECT status, reason, batch_id FROM script_pipeline_tasks WHERE ref_id=? AND variant_id=? AND approval_id=?',
                       (ref_id,draft_id,approval)).fetchone() if approval else None
    states = native_state(approval, (local[2] or '') if local else '') if approval else []
    link = next((url for platform,state,url,_ in states if platform=='douyin' and state=='published' and url), '')
    published = any(state=='published' for _,state,_,_ in states) or bool(local and local[0]=='已发布')
    frozen = published or any(state in ('publishing','submitted_pending') for _,state,_,_ in states)
    if local and local[0]=='已放弃':
        return dict(progress='已放弃', failure=local[1], url=link, published=published, frozen=frozen)
    if published:
        return dict(progress='已发布', failure='', url=link, published=True, frozen=True)
    if any(state=='failed' for _,state,_,_ in states):
        failure = next((err for _,state,_,err in states if state=='failed' and err), '发布待处理')
        return dict(progress='待处理', failure=failure, url='', published=False, frozen=frozen)
    state = local[0] if local else ''
    progress = ('等待出片' if state=='排队' else '已出片' if state in ('已出片待看片','已送收件','已排期')
                else '待处理' if state in ('待处理','已取消') else '制作中' if state else '')
    return dict(progress=progress, failure=local[1] if local and progress=='待处理' else '', url='', published=False, frozen=frozen)


def warning_lines(draft):
    recorded = draft.get('review') or {}
    notes = [str(item.get('reason') or item.get('quote') or '') for item in
             [*(recorded.get('local') or []), *((recorded.get('ai') or {}).get('issues') or [])]]
    notes.extend(f'{clause}〔核对跨境用语：{terms}〕' for clause,terms in
                 wording_warnings([*(draft.get('title_lines') or []), *(draft.get('lines') or [])]))
    return '\n'.join(dict.fromkeys(filter(None, notes)))


def payload(db, ref, draft):
    from stages import STAGES
    meta = ref.get('meta') or {}
    link = meta.get('source_page') or meta.get('url') or ref.get('url') or ''
    if not link:
        row = db.execute('SELECT url FROM links WHERE ref=? ORDER BY rowid LIMIT 1',(ref['id'],)).fetchone()
        link = row[0] if row else ''
    approval = (draft.get('approval') or {}).get('id') or ''
    colleague = ref.get('submission_source')=='同事'
    copy = raw_text(draft)
    kind = ref.get('submission_kind') if colleague else '万物荟口播'
    submission = (dict(submission_source='同事',submitter=ref.get('submitter',''),submitter_id=ref.get('submitter_id',''),
                       submission_checks=draft.get('submission_checks') or {},submission_original_ref_id=ref.get('submission_original_ref_id',''),submission_revision=review._hash([copy,kind]))
                  if colleague else dict(submission_source='MixCut'))
    return dict(id=draft['id'], ref_id=ref['id'], **copy, source_type=kind, **submission,
                stage=STAGES.get(draft.get('stage'),'') ,angle=draft.get('angle_type') or '',
                duration=draft.get('estimated_seconds') or draft.get('duration') or '',
                source_text=(ref.get('v2') or {}).get('source_text') or '', source_link=str(link),
                warnings=warning_lines(draft), status=draft.get('status') or '', approval_id=approval,
                operation_id=draft.get('feishu_operation') or '',
                **production_status(db,ref['id'],draft['id'],approval))


def queue_generated(db, ref, new_variants):
    if (ref.get('v2') or {}).get('kind') != 'spoken' or not config(db)['enabled']:
        return
    review.init(db)
    for draft in new_variants:
        if draft.get('status') == '待审批':
            registered = db.execute('SELECT 1 FROM feishu_review_jobs WHERE draft_id=?', (draft['id'],)).fetchone()
            if not registered:
                review.enqueue(db,draft['id'],payload(db,ref,draft),commit=False)


def saved_variant(db, ident):
    row = db.execute('SELECT ref_id FROM feishu_review_jobs WHERE draft_id=?',(ident,)).fetchone()
    if not row:
        return None, None
    ref = load_ref(db,row[0])
    draft = next((v for v in (ref.get('v2') or {}).get('variants', []) if v.get('id')==ident),None)
    return ref,draft


def check_expected(draft, expected):
    if not draft or raw_text(draft) != {k:expected[k] for k in ('title','body')}:
        raise ValueError('本地稿刚刚修改，等待重新比较两边内容')
    if expected.get('status') != draft.get('status') or (expected.get('approval_id') or '') != ((draft.get('approval') or {}).get('id') or ''):
        raise ValueError('本地审批刚刚变化，等待重新比较两边内容')


def withdraw_variant(db, ref_id, ident, reason, reviewer, at, *, expected=None, operation_id='', rev=None, sha256=None):
    """Archive the draft and invalidate production in one local transaction."""
    from datetime import datetime, timezone
    reason = str(reason or '').strip()
    if not reason:
        raise ValueError('请填写撤回原因')
    try:
        db.execute('BEGIN IMMEDIATE')
        pipeline.ensure(db)
        ref = load_ref(db, ref_id)
        archives = ref.get('withdrawn_creative') or []
        prior = next((x for x in archives if operation_id and x.get('operation_id') == operation_id and
                       (x.get('draft_id') or (x.get('draft') or {}).get('id')) == ident), None)
        if prior:
            pipeline.abandon(db,ref_id,ident,prior.get('reason') or reason)
            db.commit()
            return dict(published=bool(prior.get('published')), frozen=False, withdrawn=True, sha256=prior['sha256'], rev=ref['rev'])
        if rev is not None and rev != ref['rev']:
            raise ValueError('内容已更新，请刷新后操作')
        variants = (ref.get('v2') or {}).get('variants') or []
        matches = [x for x in variants if x.get('id') == ident]
        if len(matches) != 1:
            raise ValueError('稿件不存在或身份不唯一，请刷新后操作')
        draft = matches[0]
        if expected is not None:
            check_expected(draft, expected)
        digest = hashlib.sha256(json.dumps(draft, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf8')).hexdigest()
        if sha256 is not None and digest != str(sha256).lower():
            raise ValueError('稿件内容已变化，未撤回')
        state = production_status(db,ref_id,ident,(draft.get('approval') or {}).get('id') or '')
        approval = (draft.get('approval') or {}).get('id') or ''
        task = db.execute('SELECT batch_id,task_id FROM script_pipeline_tasks WHERE ref_id=? AND variant_id=? AND approval_id=?',
                          (ref_id,ident,approval)).fetchone() if approval else None
        publication_states = {s for _,s,_,_ in native_state(approval,(task[0] or '') if task else '')} if approval else set()
        pending = bool(publication_states & {'publishing','submitted_pending'})
        if state['published'] and task:
            db.execute("UPDATE script_pipeline_tasks SET status='已发布',material_waiting=0,material_review=0,next_at='',updated_at=?,"
                       "retraction_pending=MAX(retraction_pending,?) WHERE task_id=?",
                       (pipeline.now(),int(bool(task[0] and publication_states & {'draft','confirmed'})),task[1]))
        pipeline.abandon(db,ref_id,ident,reason)
        if pending or (state['frozen'] and not state['published']):
            db.commit()
            return dict(published=state['published'], frozen=True, withdrawn=False)
        ref['v2']['variants'] = [x for x in variants if x.get('id') != ident]
        ref.setdefault('withdrawn_creative', []).append(dict(kind='variant', draft_id=ident, sha256=digest,
            reason=reason, reviewer=reviewer or '', reviewed_at=at or '',
            withdrawn_at=datetime.now(timezone.utc).isoformat(), operation_id=operation_id,
            published=state['published'], draft=draft))
        save_ref(db,ref)
        return dict(published=state['published'], frozen=False, withdrawn=True, sha256=digest, rev=ref['rev'])
    except Exception:
        db.rollback()
        raise


def apply_copy(draft, kind, cfg, title, body):
    from v2_generation import estimate, review_text
    if not title.strip() or not body.strip():
        raise review.ReviewBlocked('标题或口播正文为空')
    hits = v2_batches.feishu_review_checks(title+'\n'+body,cfg)
    blocked = [hit['quote'] for hit in hits if hit['level']=='block']
    if blocked:
        raise review.ReviewBlocked('命中禁用词：'+'、'.join(dict.fromkeys(blocked)))
    incoming = {'title':title,'body':body}
    changed = incoming != raw_text(draft)
    if changed:
        draft['title_lines'] = title.split('\n')
        if body != raw_text(draft)['body']:
            draft['lines'] = body.split('\n')
            draft['opening'] = next(line for line in draft['lines'] if line.strip())
            draft['shots'] = ['' for _ in draft['lines']]
            draft['shot_files'] = []
            draft.pop('manual_binding',None)
        first_title = next(line.strip() for line in draft['title_lines'] if line.strip())
        draft['focus'] = first_title[:2]
        for key in ('approval','quality_review','last_render','publish_text_pending'):
            draft.pop(key,None)
        if (draft.get('publish_text') or {}).get('origin') != '人工编辑':
            draft.pop('publish_text',None)
        draft['status'] = '待审批'
        estimate(draft,kind,draft.get('duration') or 40)
    notes = [{'quote':original,'reason':f'建议核对跨境用语：{terms}'} for original,terms in wording_warnings([title,body])]
    level = 'warn' if notes or hits else 'pass'
    draft['review'] = dict(level=level, local=hits, ai={'risk_level':'pass','issues':notes},
                           policy=policy_key(cfg), text_hash=v2_batches.text_hash(review_text(draft)), source='feishu_local_checks')
    return changed


def callbacks(db):
    def current(ident):
        ref,draft = saved_variant(db,ident)
        if draft:
            return payload(db,ref,draft)
        if ref:
            archived = next((x for x in reversed(ref.get('withdrawn_creative') or []) if
                             (x.get('draft_id') or (x.get('draft') or {}).get('id')) == ident and x.get('operation_id')), None)
            if archived:
                return {**payload(db,ref,archived['draft']), 'withdrawn':True, 'published':bool(archived.get('published')),
                        'operation_id':archived['operation_id']}
        return None

    def unlinked(ident):
        rows = db.execute('SELECT DISTINCT ref_id FROM script_pipeline_tasks WHERE variant_id=?',(ident,)).fetchall()
        if len(rows) != 1:
            return None
        ref = load_ref(db,rows[0][0])
        variant = next((draft for draft in (ref.get('v2') or {}).get('variants', []) if draft.get('id')==ident),None)
        return payload(db,ref,variant) if variant else None

    def withdraw(ident,reason,reviewer,at,expected,*,operation_id):
        row = db.execute('SELECT ref_id FROM feishu_review_jobs WHERE draft_id=?',(ident,)).fetchone()
        if not row:
            raise ValueError('稿件尚未关联飞书审核')
        outcome = withdraw_variant(db,row[0],ident,reason,reviewer,at,expected=expected,operation_id=operation_id)
        try:
            pipeline.refresh(db,ref_id=row[0],variant_id=ident)
        except OSError:
            pass
        return outcome

    def persist(ref,draft,expected,cfg,operation_id,*,queue=False):
        try:
            db.execute('BEGIN IMMEDIATE')
            if policy_key(settings(db)) != policy_key(cfg):
                raise ValueError('品牌资料或词库已更新，请重新核对')
            live_ref,live_draft = saved_variant(db,draft['id'])
            if live_draft and live_draft.get('feishu_operation')==operation_id:
                db.commit()
                return payload(db,live_ref,live_draft)
            check_expected(live_draft,expected)
            if payload(db,live_ref,live_draft)['frozen']:
                raise ValueError('作品已发布或正在提交，原版本保留')
            draft['feishu_operation'] = operation_id
            if queue:
                pipeline.invalidate_stale(db,ref)
                pipeline.enqueue(db,ref,draft)
            elif draft.get('status') != '已通过':
                pipeline.invalidate(db,ref['id'],draft['id'])
            save_ref(db,ref)
        except Exception:
            db.rollback()
            raise
        pipeline.refresh(db,ref_id=ref['id'],variant_id=draft['id'])
        return payload(db,ref,draft)

    def approve(ident,title,body,reviewer,at,expected,*,operation_id):
        ref,draft = saved_variant(db,ident)
        if draft and draft.get('feishu_operation')==operation_id:
            return payload(db,ref,draft)
        check_expected(draft,expected)
        if ref.get('submission_source')=='同事':
            checked = draft.get('submission_checks') or {}
            if reviewer==ref.get('submitter_id') or not checked.get('checks_complete') or checked.get('duplicate'):
                raise review.ReviewBlocked('同事稿须通过自动查重并由其他授权审核人审核')
            if {'title':title,'body':body}!=raw_text(draft):
                raise review.ReviewBlocked('同事稿刚修改，完成自动检查后请重新审核')
        cfg = settings(db)
        apply_copy(draft,(ref.get('v2') or {}).get('kind'),cfg,title,body)
        try:
            v2_batches.decide(ref,draft,cfg,True,'飞书审核通过',feishu={'reviewer':reviewer,'at':at})
        except ValueError as error:
            raise review.ReviewBlocked(str(error)) from None
        return persist(ref,draft,expected,cfg,operation_id,queue=True)

    def resolve_remote(ident,title,body,expected,*,operation_id):
        ref,draft = saved_variant(db,ident)
        if draft and draft.get('feishu_operation')==operation_id:
            return payload(db,ref,draft)
        check_expected(draft,expected)
        cfg = settings(db)
        apply_copy(draft,(ref.get('v2') or {}).get('kind'),cfg,title,body)
        return persist(ref,draft,expected,cfg,operation_id)

    def rewrite(ident,opinion,expected,*,operation_id):
        from v2_generation import generate, review_text
        from writing_model import open_writer
        ref,draft = saved_variant(db,ident)
        if draft and draft.get('feishu_operation')==operation_id:
            return payload(db,ref,draft)
        check_expected(draft,expected)
        if not isinstance(opinion,str) or not opinion.strip():
            raise ValueError('请补上审核意见')
        cfg = settings(db)
        group = ref['v2']
        if ref.get('submission_source')=='同事':
            from feishu_submissions import rewrite_submission
            replacement = rewrite_submission(db,ref,draft,opinion,open_writer)
            group['variants'] = [replacement]
            return persist(ref,replacement,expected,cfg,operation_id)
        siblings = {**group,'variants':[v for v in group['variants'] if v['id']!=ident]}
        with closing(open_writer(cfg)) as writer:
            result = generate(ref,cfg,writer,group['kind'],group.get('source_text') or '',count=1,previous=siblings,
                              style='creative',stage_override=group['stage'],rewrite_variant=draft,feedback=opinion)
            replacement, = result['variants']
            replacement['writing_model'] = dict(writer.metadata)
        replacement.update(id=ident,status='待审批',voice=production_voice(db),duration=draft.get('duration') or group.get('duration'),
                           focus=replacement['title_lines'][0][:2])
        replacement['review']['text_hash'] = v2_batches.text_hash(review_text(replacement))
        group['variants'] = [replacement if v['id']==ident else v for v in group['variants']]
        return persist(ref,replacement,expected,cfg,operation_id)

    return dict(local=current,approve=approve,resolve_remote=resolve_remote,rewrite=rewrite,withdraw=withdraw,unlinked=unlinked,
                submission_payload=lambda ref,draft:payload(db,ref,draft))


def dispatch(db, request, *, adapter_factory=None):
    from feishu_adapter import FeishuAdapter, FeishuError, parse_table_url
    action = request['action']
    cfg = config(db)
    if action in ('v2-feishu-settings','v2-feishu-status'):
        return compose_status(db)
    if action == 'v2-feishu-save':
        try:
            save_config(db,request,request.get('has_secret') is True)
        except FeishuError as error:
            raise ValueError(str(error)) from None
        return compose_status(db)
    if action != 'v2-feishu-test' and not cfg['enabled']:
        return {**compose_status(db),'ok':False}
    pipeline.ensure(db)
    db.commit()
    if action == 'v2-feishu-push':
        entries = request.get('items') or [request]
        if not isinstance(entries,list) or len(entries)>100:
            raise ValueError('请选择一至一百篇待审批稿件')
        queued = 0
        try:
            db.execute('BEGIN IMMEDIATE')
            review.init(db)
            for entry in entries:
                ref = load_ref(db,entry.get('ref_id'))
                ident = entry.get('variant_id')
                draft = v2_batches.find_variant(ref,ident)
                if draft.get('status')!='待审批' or ref['v2'].get('kind')!='spoken':
                    raise ValueError('只可送飞书审核尚未审批的万物荟口播')
                if not db.execute('SELECT 1 FROM feishu_review_jobs WHERE draft_id=?',(ident,)).fetchone():
                    queued += review.enqueue(db,ident,payload(db,ref,draft),commit=False)
            db.commit()
        except Exception:
            db.rollback()
            raise
        result = compose_status(db)
        return {**result,'ok':True,'count':queued,'message':f'新增 {queued} 篇飞书待同步稿，后台将自动送审'}
    if action == 'v2-feishu-resolve':
        with v2_batches.batch_lock(DATA/'飞书审稿后台'):
            review.resolve(db,request.get('variant_id'),request.get('choice'),callbacks(db))
        return {**compose_status(db),'ok':True}
    if action not in ('v2-feishu-test','v2-feishu-sync','v2-feishu-row','v2-feishu-submit'):
        raise ValueError('未知的飞书审稿操作')
    sync_started = False
    try:
        app = (request.get('app_id') or cfg['app_id']) if action=='v2-feishu-test' else cfg['app_id']
        link = (request.get('table_url') or cfg['table_url']) if action=='v2-feishu-test' else cfg['table_url']
        token,table = parse_table_url(link)
        adapter = (adapter_factory or FeishuAdapter)(app,request.get('app_secret') or '')
        if action == 'v2-feishu-submit':
            import uuid
            from feishu_submission_checks import analyze_submission
            if os.environ.get('MIXCUT_WORKSTATION_MODE') != 'colleague': raise ValueError('仅同事模式可使用投稿入口')
            name=cfg.get('submitter_name',''); ident=cfg.get('submitter_id','')
            person=adapter.resolve_person(name,ident)
            if request.get('ref_id') and request.get('variant_id'):
                ref=load_ref(db,request['ref_id']); draft=v2_batches.find_variant(ref,request['variant_id'])
                if (ref.get('v2') or {}).get('kind')!='spoken' or draft.get('status')!='待审批': raise ValueError('只可投稿待审批的工厂口播')
                copy=raw_text(draft); exclude=ref['id']
            else:
                copy={'title':request.get('title'),'body':request.get('body')}; exclude=''
            if not all(isinstance(copy[k],str) and copy[k].strip() for k in ('title','body')): raise ValueError('请填写标题和口播正文')
            adapter.ensure_fields(token,table,TABLE_FIELDS+SUBMISSION_FIELDS)
            records=adapter.list_records(token,table)
            external=[]
            for row in records:
                f=row.get('fields') or {}; body=f.get('口播正文'); title=f.get('标题')
                if isinstance(body,str) and body.strip() and isinstance(title,str):
                    external.append(dict(ref=str(row.get('record_id') or ''),origin='飞书表',title=title,body=body,object='',angle=''))
            result=analyze_submission(db,copy['title'],copy['body'],'spoken',exclude_ref=exclude,external_candidates=external)
            if result.get('duplicate'): return dict(ok=False,message='投稿重复：'+result['duplicate'])
            key=hashlib.sha256((token+'\0'+table+'\0'+person['open_id']+'\0'+copy['title']+'\0'+copy['body']).encode('utf8')).digest()
            client_token=str(uuid.UUID(bytes=key[:16],version=4))
            row=adapter.create_record(token,table,{'标题':copy['title'],'口播正文':copy['body'],'类型':'工厂口播','来源':'同事',
                '实际投稿人':[{'id':person['open_id']}],'审核状态':'待审核','自动检查':'待后台复核'},client_token)
            if not row.get('record_id'): raise ValueError('飞书未返回投稿记录编号')
            confirmed=adapter.get_record(token,table,row['record_id'])
            if (confirmed.get('fields') or {}).get('标题')!=copy['title'] or (confirmed.get('fields') or {}).get('口播正文')!=copy['body']:
                raise ValueError('投稿行回读不一致，请检查飞书记录')
            from feishu_submissions import reconcile
            review.init(db)
            reconcile(db,adapter,token,table,[confirmed],callbacks(db),set(cfg['reviewer_ids']),source_ref=exclude)
            linked=db.execute('SELECT draft_id,state FROM feishu_review_jobs WHERE record_id=?',(row['record_id'],)).fetchone()
            if not linked: return dict(ok=False,record_id=row['record_id'],message='飞书行已创建，但本机绑定未完成，请等待后台同步')
            return dict(ok=True,record_id=row['record_id'],variant_id=linked[0],state=linked[1],message='已投稿并建立本机绑定，等待审核')
        if action == 'v2-feishu-row':
            ident = request.get('variant_id')
            review.init(db)
            binding = db.execute('SELECT record_id FROM feishu_review_jobs WHERE draft_id=?',(ident,)).fetchone()
            if not binding or not binding[0]:
                return dict(ok=False,message='该稿尚无飞书行号')
            record = adapter.get_record(token,table,binding[0])
            fields = record.get('fields') or {}
            if record.get('record_id')!=binding[0] or fields.get('稿件编号')!=ident:
                return dict(ok=False,message='飞书行与本地稿件编号不一致')
            local = callbacks(db)['local'](ident) or {}
            return dict(ok=True,record_id=binding[0],variant_id=ident,review_status=fields.get('审核状态'),
                        title=fields.get('标题'),title_matches_local=fields.get('标题')==local.get('title'),
                        body_matches_local=fields.get('口播正文')==local.get('body'),progress=fields.get('制作进度'),
                        local_status='已放弃' if local.get('withdrawn') else local.get('status'),
                        version=fields.get('版本'),failure=fields.get('失败原因'),last_sync=fields.get('最后同步时间'),
                        source=fields.get('来源'),submission_check=fields.get('自动检查'),
                        submitter=local.get('submitter'),kind=fields.get('类型'))
        if action == 'v2-feishu-test':
            fields = adapter.list_fields(token,table)
            has_sample = adapter.probe_record_access(token,table)
            name=str(request.get('submitter_name') or cfg.get('submitter_name') or '').strip()
            try:
                person=adapter.resolve_person(name,request.get('submitter_id') or cfg.get('submitter_id') or '') if name else None
            except FeishuError as error:
                if error.kind in ('permission','table_access'):
                    return dict(ok=False,can_read=True,can_write=None,message='可以读表。投稿人核对缺少飞书权限 contact:contact:readonly_as_app，或人员未纳入应用通讯录可见范围。')
                raise
            return dict(ok=True,can_read=True,can_write=None,has_sample=has_sample,
                        field_count=len(fields), message='表头和记录读取成功。写入权限未验证。'+('投稿人已通过通讯录核对。' if person else ''), submitter=person)
        with v2_batches.batch_lock(DATA/'飞书审稿后台'):
            # The settings can be disabled while another client is starting a poll.
            if config(db) != cfg:
                return {**compose_status(db),'ok':False,'message':'飞书设置已更新，等待下一轮同步'}
            abandonment_only = request.get('abandonments_only') is True
            if not abandonment_only:
                adapter.ensure_fields(token,table,SUBMISSION_FIELDS if request.get('submissions_only') is True else TABLE_FIELDS+SUBMISSION_FIELDS)
            if request.get('submission_fields_only') is True:
                names = {f['field_name'] for f in SUBMISSION_FIELDS}
                actual = {f['field_name']:f['type'] for f in adapter.list_fields(token,table) if f.get('field_name') in names}
                return dict(ok=all(actual.get(f['field_name'])==f['type'] for f in SUBMISSION_FIELDS),
                            message='飞书投稿列已回读',submission_fields=actual)
            sync_started = True
            result = review.sync(db,adapter,{'enabled':True,'app_token':token,'table_id':table,'reviewers':cfg['reviewer_ids'],
                                            'abandonments_only':abandonment_only,
                                            'submissions':not abandonment_only,'submissions_only':request.get('submissions_only') is True},callbacks(db),
                                 sensitive=(request.get('app_secret') or '',))
            with db:
                db.execute("DELETE FROM feishu_review_notice WHERE kind IN ('auth','permission','table_access','transient','not_found','invalid','conflict','other')")
        audit = result.get('abandonment',{})
        return {**compose_status(db),'ok':not audit.get('problems'), 'abandonment':audit}
    except FeishuError as error:
        if action == 'v2-feishu-sync':
            if sync_started:
                return {**compose_status(db),'ok':False}
            review.init(db)
            old = db.execute('SELECT message FROM feishu_review_notice WHERE kind=?',(error.kind,)).fetchone()
            if not old or old[0]!=str(error):
                with db:
                    db.execute('INSERT OR REPLACE INTO feishu_review_notice VALUES(?,?,?)',(error.kind,str(error),review._now()))
            return {**compose_status(db),'ok':False,'message':str(error)}
        return dict(ok=False,message=str(error))
    except Exception:
        if sync_started:
            return {**compose_status(db),'ok':False}
        raise
