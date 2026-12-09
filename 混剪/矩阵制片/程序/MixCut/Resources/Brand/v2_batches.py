"""Review and deliver complete scripts. Each batch pins the actual human decision."""
from collections import Counter
from contextlib import contextmanager, redirect_stdout, nullcontext
from datetime import datetime, timezone
import hashlib
import errno
import io
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

from store import DATA, HERE, atomic, dump, load_ref, policy_key, settings, sha, configured_voices, production_voice, require_enabled_voice
from runtime_paths import path as runtime_path, settings as path_settings


def now():
    return datetime.now(timezone.utc).isoformat()


def text_hash(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def save_failed_film_qc(result, report):
    """Keep a failed candidate and the exact sampled frames for diagnosis."""
    from store import BIN
    digest=result['sha256'];source=Path(result['file'])
    if sha(source)!=digest or report.get('sha256')!=digest:raise ValueError('失败质检与成片指纹不符')
    folder=DATA/'成片质检待处理'/digest;folder.mkdir(parents=True,exist_ok=True)
    target=folder/'候选成片.mp4'
    if not target.exists():shutil.copyfile(source,target)
    if sha(target)!=digest:raise ValueError('质检候选归档指纹不符')
    metrics=report.get('metrics') or {};findings=report.get('findings') or []
    output=folder/'质检报告.json'
    evidence={'file':str(target),'sha256':digest,'result':{**result,'file':str(target)},'quality_check':report,'frames':[]}
    atomic(output,json.dumps(evidence,ensure_ascii=False,indent=2))
    failed_shots={f.get('shot_index') for f in findings if f.get('check')=='source_overlay' and type(f.get('shot_index')) is int}
    frames=[]
    def capture(path,second,name,kind,index):
        output=folder/name
        proc=subprocess.run([str(runtime_path('ffmpeg')),'-nostdin','-v','error','-y','-ss',str(second),'-i',str(path),'-frames:v','1',str(output)],
                            capture_output=True,timeout=60,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if proc.returncode or not output.is_file():raise ValueError('失败质检取证抽帧失败')
        frames.append({'kind':kind,'shot_index':index,'source':str(path),'seconds':second,'file':str(output),'sha256':sha(output)})
    for index,check in enumerate(metrics.get('source_overlay_checks') or []):
        if index not in failed_shots:continue
        path=Path(check['source'])
        if sha(path)!=check['sha256']:raise ValueError('失败质检源文件指纹变化')
        for frame,second in enumerate(check.get('sample_seconds') or []):
            capture(path,float(second),f'source-{index+1:02d}-{frame+1:03d}.png','source',index)
    for i,second in enumerate(sorted({float(row['seconds']) for row in metrics.get('unexplained_ocr') or []})):
        capture(target,second,f'film-{i+1:03d}.png','film',None)
    evidence['frames']=frames;atomic(output,json.dumps(evidence,ensure_ascii=False,indent=2))
    return output


def script_hash(variant):
    return text_hash(dump([variant['title_lines'], variant['lines']]))


def find_variant(ref, key):
    item = next((v for v in (ref.get('v2') or {}).get('variants', []) if v['id'] == key), None)
    if item is None:
        raise ValueError('找不到所选整篇稿件，请刷新')
    return item


def check_scope(ref):
    if ref.get('reference_purpose') == '补镜' or ref.get('scope_status') in (
        '包装类', 'AI生成', '非工厂场景', '非四剂型', '异业', '食品用途待核', '待逐镜核验'
    ):
        raise ValueError('这条来源不在工厂文案范围内')


def check_group(ref, draft):
    from stages import company_quote, certificate_issue
    from stage_quality import body_issues
    group = ref.get('v2') or {}
    speech = ''.join(draft['lines'])
    group_peers = [x for x in group.get('variants', []) if x['id'] != draft['id']]
    issues = body_issues(draft, group_peers, draft['stage'], company_quote(draft['stage']))
    if issues:
        raise ValueError(' '.join(issues))
    if draft['stage'] == 'certificate':
        cert = next((n for n in ('自由销售证', '香港原产地证', '产品检查证书') if n in draft.get('object', '')), None)
        if cert:
            issue = certificate_issue(''.join(draft['title_lines']) + speech, speech, cert)
            if issue:
                raise ValueError(issue)


def feishu_review_checks(text, cfg):
    from compliance import local_check, stage_policy
    policy = stage_policy(cfg)
    rules = {**cfg['rules'], 'categories':[*cfg['rules']['categories'],*policy['rules']['categories']]}
    return local_check(text,rules,policy)


def check_review(ref, draft, cfg, *, feishu_approval=False):
    from compliance import local_check, stage_policy
    from factory_product_scope import excluded_terms
    from stages import ending_issue
    from v2_generation import review_text

    check_scope(ref)
    group = ref.get('v2') or {}
    if draft.get('stage') != group.get('stage') or not draft.get('lines'):
        raise ValueError('稿件缺少正文或与当前环节不符，请重新生成')
    speech = ''.join(draft['lines'])
    feishu_approval = feishu_approval or (draft.get('approval') or {}).get('source') == 'feishu'
    if feishu_approval:
        if not speech.strip() or not ''.join(draft.get('title_lines') or []).strip():
            raise ValueError('标题或口播正文为空')
    else:
        message = ending_issue(draft['stage'], speech)
        if message:
            raise ValueError(message)
        check_group(ref, draft)
    body = review_text(draft)
    if '贴牌' in body or excluded_terms(''.join(draft['title_lines']) + speech):
        raise ValueError('稿件用语或产品超出当前业务范围，请编辑后复审')
    review = draft.get('review') or {}
    if review.get('level') not in ('pass','warn') or review.get('policy') != policy_key(cfg) or review.get('text_hash') != text_hash(body):
        raise ValueError('复审记录已过期或正文有禁止项，请重新复审')
    hits = feishu_review_checks(body,cfg) if feishu_approval else local_check(body,stage_policy(cfg)['rules'],cfg)
    if any(hit['level'] == 'block' for hit in hits):
        raise ValueError('稿件命中禁止项，请编辑后复审')
    quality = draft.get('quality_review') or {}
    if not feishu_approval and quality.get('text_hash') == text_hash(body) and quality.get('status') in ('需修改', '来源待核'):
        raise ValueError('独立核查要求修改或核对来源')
    return script_hash(draft)


def decide(ref, draft, cfg, approve, reason='', expected_hash=None, *, feishu=None):
    digest = script_hash(draft)
    if expected_hash and expected_hash != digest:
        raise ValueError('正文或标题已变化，请刷新后重新审稿')
    if approve:
        if ref.get('submission_source')=='同事' and not feishu:
            raise ValueError('同事稿请由授权审核人在飞书审核')
        if feishu:
            check_review(ref, draft, cfg, feishu_approval=True)
        else:
            check_review(ref, draft, cfg)
    status = '已通过' if approve else '已驳回'
    decision = draft.get('approval') or {}
    if draft.get('status') == status and decision.get('text_hash') == digest and decision.get('policy') == policy_key(cfg):
        return
    draft.update(status=status, approval={'id':uuid.uuid4().hex, 'status':status, 'text_hash':digest,
        'policy':policy_key(cfg), 'stage':draft.get('stage'), 'at':now(), 'reason':str(reason or '')})
    if feishu:
        draft['approval'].update(source='feishu', reviewer=feishu['reviewer'], reviewed_at=feishu['at'])


def export_scripts(db, ref_ids, output_path=None):
    from stages import STAGES

    if not ref_ids:
        raise ValueError('请选择需要导出的来源')
    refs = [load_ref(db, key) for key in dict.fromkeys(ref_ids)]
    refs = [ref for ref in refs if (ref.get('v2') or {}).get('stage') != 'customs']
    if not refs:
        raise ValueError('所选来源均为已停用环节，不能导出送审')
    path = Path(output_path).expanduser() if output_path else DATA / '文案送审' / ('环节口播-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f') + '.md')
    if path.suffix.lower() != '.md':
        raise ValueError('口播文稿须导出为 Markdown 文件')
    chunks = ['# 万物荟跨境保健食品口播文案', '']
    count = 0
    for number, ref in enumerate(refs, 1):
        check_scope(ref)
        group = ref.get('v2') or {}
        drafts = [draft for draft in (group.get('variants') or []) if draft.get('stage') != 'customs']
        if not drafts and group.get('stage') != 'none':
            raise ValueError(f'来源「{ref["title"]}」尚未生成，未写入导出文件')
        stage = STAGES.get(group.get('stage'), '待判断')
        chunks.extend([f'## 原片 {number:02d}　{ref["title"]}', '', f'**对应环节**　{stage}。{group.get("stage_reason", "")}', ''])
        for draft in drafts:
            count += 1
            title = '　'.join(draft['title_lines'])
            source_hook = (draft.get('source_hook') or '原片无口播开头').replace('贴牌', '〔原片用语略〕')
            chunks.extend([f'### {count:02d}　{title}', '',
                f'**切入角度**　{draft["angle_type"]}　｜　**钩子类型**　{draft["hook_type"]}　｜　**具体对象**　{draft["object"]}', '',
                f'**原文钩子**　{source_hook}', '',
                f'**改稿钩子**　{draft["lines"][0]}', '', f'**选择理由**　{draft.get("hook_reason", "")}', '',
                f'**预计口播**　约 {round(draft["estimated_seconds"])} 秒　｜　**审批状态**　{draft.get("status", "待审批")}', '',
                *[line + '  ' for line in draft['lines']], ''])
    atomic(path, '\n'.join(chunks))
    return {'path':str(path.resolve()), 'folder':str(path.resolve().parent), 'count':count, 'ref_count':len(refs)}


def load_batch(db, key):
    row = db.execute('SELECT data FROM script_batches WHERE id=?', (key,)).fetchone()
    if row is None:
        raise ValueError('未找到整篇文案批次')
    return json.loads(row[0])


def list_batches(db):
    from render import require_current_voice
    batches = [json.loads(row[0]) for row in db.execute('SELECT data FROM script_batches ORDER BY rowid DESC')]
    for batch in batches:
        for item in batch.get('items', []):
            film = item.get('film')
            if not film: continue
            try:
                require_current_voice(film)
                item['voice_status'] = '当前'
            except (OSError, ValueError, KeyError, TypeError) as exc:
                item['voice_status'] = '需重做'
                item['voice_reason'] = str(exc)
    return batches


def save_batch(db, batch):
    db.execute('UPDATE script_batches SET data=?, rev=rev+1 WHERE id=?', (dump(batch), batch['id']))


def approved(db, item, cfg):
    from script_pipeline import require_not_abandoned
    require_not_abandoned(db,item['ref_id'],item['variant_id'])
    ref = load_ref(db, item['ref_id'])
    variant = find_variant(ref, item['variant_id'])
    digest = check_review(ref, variant, cfg)
    decision = variant.get('approval') or {}
    if variant.get('status') != '已通过' or decision.get('status') != '已通过' or decision.get('text_hash') != digest or decision.get('policy') != policy_key(cfg) or decision.get('stage') != variant['stage']:
        raise ValueError('所选稿件须由人员逐篇审批通过')
    if 'approval_id' in item and (item['approval_id'] != decision['id'] or item['text_hash'] != digest):
        raise ValueError('批次中的稿件或审批已变化，请重新组批')
    return ref, variant, decision


def create_batch(db, name, items, *, batch_id=None):
    if not isinstance(items, list) or not items:
        raise ValueError('请选择已通过的整篇文案')
    with db:
        db.execute('BEGIN IMMEDIATE')
        cfg = settings(db)
        key = batch_id or (datetime.now().strftime('%Y%m%d') + '-' + uuid.uuid4().hex[:12])
        existing = db.execute('SELECT data FROM script_batches WHERE id=?', (key,)).fetchone()
        if existing:
            batch = json.loads(existing[0])
            if [(x['ref_id'],x['variant_id']) for x in batch['items']] != [(x.get('ref_id'),x.get('variant_id')) for x in items]:
                raise ValueError('自动批次身份冲突')
            for item in batch['items']: approved(db, item, cfg)
            return batch
        selected = []
        seen = set()
        for item in items:
            identity = (item.get('ref_id'), item.get('variant_id'))
            if identity in seen:
                raise ValueError('不能在同一批次重复选择稿件')
            seen.add(identity)
            ref, draft, decision = approved(db, item, cfg)
            selected.append({'ref_id':ref['id'], 'variant_id':draft['id'], 'title':''.join(draft['title_lines']),
                'stage':draft['stage'], 'voice':production_voice(db, draft.get('voice')), 'approval_id':decision['id'],
                'text_hash':decision['text_hash'], 'approved_at':decision['at']})
        from stages import STAGES
        counts = Counter(row['stage'] for row in selected)
        batch = {'id':key, 'name':str(name or key), 'status':'待制作', 'created_at':now(), 'items':selected,
                 'coverage':{stage:counts[stage] for stage in STAGES if stage != 'none'}, 'output_dir':str(batch_folder({'id':key}))}
        db.execute('INSERT INTO script_batches(id,rev,data) VALUES(?,0,?)', (key, dump(batch)))
    return batch


def voice_rotation(db):
    exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='voice_rotation'").fetchone()
    count = db.execute('SELECT COUNT(*) FROM voice_rotation').fetchone()[0] if exists else 0
    cycle = configured_voices(db)
    return {'cycle': cycle, 'next_voice': cycle[count % len(cycle)]}


def rotation_voice(db, identity):
    exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='voice_rotation'").fetchone()
    row = db.execute('SELECT voice FROM voice_rotation WHERE identity=?', (identity,)).fetchone() if exists else None
    return row[0] if row and row[0] in configured_voices(db) else voice_rotation(db)['next_voice']


def rotation_commit(db, identity, voice):
    db.execute('CREATE TABLE IF NOT EXISTS voice_rotation (identity TEXT PRIMARY KEY, voice TEXT NOT NULL, created_at TEXT NOT NULL)')
    db.execute('INSERT OR IGNORE INTO voice_rotation(identity,voice,created_at) VALUES(?,?,?)',
               (identity, voice, now()))


@contextmanager
def rotation_lock():
    # Serialize selection through successful persistence, including across processes.
    DATA.mkdir(parents=True, exist_ok=True)
    with (DATA / '.voice-rotation.lock').open('a+b') as stream:
        if stream.tell() == 0:
            stream.write(b'0'); stream.flush()
        stream.seek(0)
        if os.name == 'nt':
            import msvcrt
            while True:
                try:
                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError as exc:
                    if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                        raise
                    time.sleep(0.25)
        else:
            import fcntl
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            stream.seek(0)
            if os.name == 'nt':
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def feishu_render_title(lines):
    visible = [value.strip() for value in lines if value.strip()]
    if len(visible)==2 and max(map(len,visible))<=30:
        return visible
    text = ''.join(visible)
    if len(text)<2:
        return visible
    # Keep the exact wording in storage. This split only arranges the cover.
    left,right = max(1,len(text)-30),min(30,len(text)-1)
    if left>right:
        return visible
    midpoint = len(text)/2
    split = min(range(left,right+1),key=lambda pos: (abs(pos-midpoint)+(0 if text[pos-1] in '，。？、！？,.?!' else 3),pos))
    return [text[:split],text[split:]]


def render_one(db, ref, variant, cfg, folder=None, reserved=None, model=None, voice=None, music_identity=None, *, enforce_qc=False, on_stage=None, repair=None):
    from compliance import normalized
    from v2_video import render_variant
    from script_pipeline import DraftAbandoned, require_not_abandoned

    def check_active():
        require_not_abandoned(db,ref['id'],variant['id'])

    def stage(name, detail=''):
        check_active()
        if on_stage:
            on_stage(name, detail)

    check_active()
    if ref.get('submission_kind') == '公众号科普':
        raise ValueError('公众号科普须使用 02-公众号科普.cmd 作者工程，不能进入混剪渲染')
    check_review(ref, variant, cfg)
    group = ref['v2']
    converted = dict(variant)
    converted['_music_identity'] = music_identity
    if repair and repair.get('line_seeds'):
        converted['_sentence_seeds'] = repair['line_seeds']
    converted['voice'] = production_voice(db, voice or converted.get('voice') or group.get('voice'))
    files = [] if group['kind'] == 'spoken' else (variant.get('shot_files') or [])
    specs = []
    descriptions = variant.get('shots') or []
    if not descriptions or any(not str(description).strip() for description in descriptions):
        descriptions = list(variant['lines'])
    feishu_copy = (variant.get('approval') or {}).get('source') == 'feishu'
    if feishu_copy:
        nonblank = [index for index,line in enumerate(variant['lines']) if line.strip()]
        converted['lines'] = [variant['lines'][index].strip() for index in nonblank]
        if len(descriptions)==len(variant['lines']):
            descriptions = [descriptions[index] for index in nonblank]
        if len(files)==len(variant['lines']):
            files = [files[index] for index in nonblank]
        converted['title_lines'] = feishu_render_title(variant['title_lines'])
    if model is not None and hasattr(model, 'close'):
        model.close()
    for i, description in enumerate(descriptions):
        spec = {'description':description, 'stage':variant.get('stage','')}
        if i < len(files) and files[i].get('file') and i not in (repair or {}).get('shot_indices', []):
            item = files[i]
            spec.update(file=item['file'], source_start=float(item.get('source_start', 0)))
            spec.update({k:item[k] for k in ('crop', 'fit', 'label') if k in item})
        elif i < len(files) and files[i].get('segments') and i not in (repair or {}).get('shot_indices', []):
            spec['segments'] = files[i]['segments']
        specs.append(spec)
    focus = variant.get('focus') or converted['title_lines'][0][:2]
    if feishu_copy and not any(focus in line for line in converted['title_lines']):
        focus = converted['title_lines'][0][:2]
    converted.update(shots=specs,focus=focus)
    if group['kind'] == 'subtitles':
        converted['duration'] = variant['estimated_seconds']
    result = render_variant(db, ref, cfg, converted, folder, reserved=reserved, on_stage=stage, check_active=check_active)
    try:
        result['voice'] = converted['voice']
        if group.get('kind') == 'spoken':
            from render import require_current_voice
            require_current_voice(result)
        if on_stage and result.get('voice_evidence'):
            try:
                voice_report = json.loads(Path(result['voice_evidence']).read_text(encoding='utf-8-sig'))
                for sentence in voice_report.get('sentences', []):
                    if sentence.get('suggested_listen'):
                        on_stage('质检', sentence.get('warning') or ('建议听第%d句' % sentence['index']))
            except DraftAbandoned:
                raise
            except (OSError, ValueError, TypeError, KeyError):
                pass
        if enforce_qc and group.get('kind') == 'spoken':
            stage('质检')
            from film_qc import check_film
            qc = check_film(result, script_text=''.join(variant['lines']), title_lines=converted['title_lines'], bgm_enabled=cfg.get('bgm_enabled', True))
            check_active()
            result['quality_check'] = qc
            if qc.get('sha256') != result['sha256']:
                raise ValueError('成片质检未绑定当前文件指纹')
            if qc.get('passed') is not True:
                try:
                    evidence=save_failed_film_qc(result,qc)
                    detail='；完整报告：'+str(evidence)
                except (OSError,ValueError,subprocess.SubprocessError) as exc:
                    detail='；保存质检取证失败：'+str(exc)
                raise ValueError('成片质检未通过：' + json.dumps(qc.get('findings', []), ensure_ascii=False)+detail)
        check_active()
    except DraftAbandoned:
        output = Path(result['file'])
        caption = Path(result['subtitle_file']) if result.get('subtitle_file') else None
        if caption is not None and caption.resolve()==output.with_suffix('.srt').resolve():
            caption.unlink(missing_ok=True)
        output.unlink(missing_ok=True)
        raise
    result.update(rendered_at=now(), voice=converted['voice'],
                  speech_chars=len(normalized(''.join(variant['lines']))),
                  speech_seconds=result['seconds'] if group['kind'] == 'spoken' else 0)
    return result


@contextmanager
def batch_lock(folder):
    # OS file locks release automatically if a worker is interrupted.
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / '.批次.lock').open('a+b') as stream:
        stream.seek(0)
        if os.name == 'nt':
            import msvcrt
            try:
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise ValueError('该批次正在制作或交付') from exc
        else:
            import fcntl
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def batch_folder(batch):
    root = runtime_path('output') if path_settings().get('output') else DATA/'整篇成片'
    return (root / batch['id']).resolve()


def current_film_qc(film):
    report=film.get('quality_check') or {}
    if report.get('passed') is not True or report.get('sha256')!=film.get('sha256'):return False
    if film.get('footage_frame_required'):
        checks = (report.get('metrics') or {}).get('footage_frame_checks') or []
        shots = film.get('shots') or []
        if not shots or len(checks) != len(shots):
            return False
        if any(not shot.get('footageFrame') or check.get('passed') is not True
               or check.get('shot_index') != i for i,(shot,check) in enumerate(zip(shots,checks))):
            return False
    try:
        from film_qc import SUBTITLE_QC_VERSION
        subtitle_metrics=report.get('metrics') or {}
        if subtitle_metrics.get('subtitle_qc_version')!=SUBTITLE_QC_VERSION:return False
        if subtitle_metrics.get('subtitle_policy_sha256')!=sha(HERE/'caption_display.py'):return False
        stream=subtitle_metrics.get('subtitle_stream_check') or {};cards=subtitle_metrics.get('subtitle_card_checks') or []
        if not stream.get('passed') or not cards:return False
        for item in cards:
            if not (item.get('card_check') or {}).get('passed') or not (item.get('frame_check') or {}).get('passed') or sha(Path(item['card']))!=item['card_sha256']:return False
        for cut in stream.get('cuts') or []:
            if sha(Path(cut['file']))!=cut['sha256']:return False
        if not stream.get('cuts'):return False
        if film.get('subtitle_file'):
            subtitle=Path(film['subtitle_file'])
            if not subtitle.is_file() or sha(subtitle)!=film.get('subtitle_sha256') or sha(subtitle)!=(report.get('metrics') or {}).get('subtitle_file_sha256'):return False
    except (ImportError,AttributeError,OSError,ValueError,KeyError,TypeError):return False
    if 'sound_effects_enabled' in film:
        try:
            option=film['sound_effects_enabled']
            rendered=film['audio']['sound_effects']
            measured=report['metrics']['sound_effects']
            events=rendered['events']
            if type(option) is not bool or option is not rendered['enabled'] or option is not measured['enabled']:
                return False
            if len(events)!=measured['count'] or len(events)!=len(measured['event_checks']) or (not option and events):
                return False
            if any(sha(Path(event['file']))!=event['sha256'] for event in events):
                return False
            effects=film['audio'].get('effects_master')
            if effects and sha(Path(effects))!=film['audio']['effects_master_sha256']:
                return False
        except (AttributeError, KeyError, OSError, TypeError, ValueError):
            return False
    bgm=film.get('bgm_enabled')
    if bgm is None:
        if not isinstance(film.get('audio'),dict):return False
        bgm=bool(film['audio'].get('source'))
    if not bgm:return True
    try:
        from film_qc import MIX_BALANCE_QC_VERSION, mix_evidence_valid, mix_gap_valid
        metrics=report['metrics'];rules=json.loads(Path(str(runtime_path('workspace') / 'WHFactory/project/work/wanwuhui_1125/制作规则.json')).read_text(encoding='utf-8-sig'))['music']
        versions={MIX_BALANCE_QC_VERSION}
        if 'sound_effects_enabled' not in film and not (film.get('audio') or {}).get('sound_effects'):
            versions.add('final-stems-aac-fitted-v2')
        if (metrics.get('mix_balance_qc_version') not in versions or not metrics.get('stem_files_verified') or
            metrics.get('speaking_gap_target_db')!=float(rules['speaking_margin_target_db']) or
            metrics.get('speaking_gap_tolerance_db')!=float(rules['speaking_margin_tolerance_db'])):return False
        if not mix_evidence_valid(metrics) or not mix_gap_valid(metrics['speaking_gap_db'],rules['speaking_margin_target_db'],rules['speaking_margin_tolerance_db']):return False
        if (not math.isfinite(float(metrics['true_peak_dbtp'])) or not math.isfinite(float(metrics['integrated_lufs'])) or
            float(metrics['true_peak_dbtp'])> -1.7 or not -20<=float(metrics['integrated_lufs'])<= -12):return False
        manifest=json.loads(Path(film['factory_manifest']).read_text(encoding='utf-8-sig')); stage=Path(manifest['stage']).resolve();audio=manifest['audio']
        source=Path(audio['source'])
        if not source.is_file() or sha(source)!=audio['source_sha256']:
            # A catalog edit does not change an already verified soundtrack.
            # Bind the saved selection to the source tested against this film's
            # archived music stem. Fresh renders always decode the actual file.
            if ((film.get('music_selection') or {}).get('track_sha256')!=audio['source_sha256'] or
                    metrics.get('music_source_windows',0)<1):
                return False
        for key in ('narration_master','voice_master','music_master','mix_master'):
            source=Path(audio[key]).resolve()
            if stage not in source.parents or sha(source)!=audio[key+'_sha256']:return False
        return metrics.get('speech_source',{}).get('sha256')==audio['narration_master_sha256']
    except (OSError,ValueError,KeyError,TypeError,ImportError):return False

def ensure_film_quality(film, path, draft, cfg):
    """Require current file-bound QC; recheck old films without a valid proof."""
    existing=film.get('quality_check') or {}
    if current_film_qc(film):
        return False
    result={**film,'file':str(path)}
    if not result.get('cues') or not result.get('subtitles') or not result.get('shots'):
        manifest_path=Path(film.get('factory_manifest') or '')
        if manifest_path.is_file():
            manifest=json.loads(manifest_path.read_text('utf-8-sig'))
            stage=Path(manifest.get('stage') or manifest_path.parent)
            cues_file=stage/'cues.json'
            if cues_file.is_file():
                frames=json.loads(cues_file.read_text('utf-8-sig'))
                cues=[{'text':x['text'],'start':x['first']/25,'end':x['last']/25} for x in frames]
                if not result.get('cues'): result['cues']=cues
                if not result.get('subtitles'): result['subtitles']=cues
            if not result.get('shots'): result['shots']=manifest.get('shots')
    bgm=film.get('bgm_enabled')
    if bgm is None:
        audio=film.get('audio')
        if not isinstance(audio,dict): raise ValueError('历史成片缺少配乐配置，无法重做质检')
        bgm=bool(audio.get('source'))
    from film_qc import check_film
    titles = feishu_render_title(draft['title_lines']) if (draft.get('approval') or {}).get('source')=='feishu' else draft['title_lines']
    report=check_film(result,script_text=''.join(draft['lines']),title_lines=titles,bgm_enabled=bgm)
    if report.get('sha256')!=film.get('sha256') or report.get('passed') is not True:
        raise ValueError('成片质检未通过或未绑定当前文件：'+json.dumps(report.get('findings',[]),ensure_ascii=False))
    film['quality_check']=report
    return True


def render(db, key, model=None, redo_variant=None, *, enforce_qc=False, on_stage=None, repair=None):
    batch = load_batch(db, key)
    folder = batch_folder(batch)
    with batch_lock(folder):
        batch = load_batch(db, key)
        cfg = settings(db)
        for item in batch['items']:
            approved(db, item, cfg)
        reserved = []
        if redo_variant:
            if batch.get('status') == '已送收件目录':
                raise ValueError('已送收件目录的批次不能原位重做，请新建批次')
            selected = [item for item in batch['items'] if item['variant_id'] == redo_variant]
            if len(selected) != 1 or not selected[0].get('film'):
                raise ValueError('只能重做本批已出片的指定稿件')
            for index, other in enumerate(batch['items']):
                if other['variant_id'] == redo_variant:
                    continue
                other_film = other.get('film') or {}
                other_path = folder / str(other_film.get('file') or f'{index + 1:02d}-{other["variant_id"]}.mp4')
                if other_path.resolve().parent != folder: raise ValueError('其他成片路径不在批次目录')
                if not other_path.is_file() or other_film.get('sha256') != sha(other_path):
                    raise ValueError('其他成片尚未完成或指纹不符，不能重做指定项')
                reserved.extend(other_film.get('source_ranges') or [])
        for i, item in enumerate(batch['items']):
            if redo_variant and item['variant_id'] != redo_variant:
                continue
            film = item.get('film') or {}
            path = folder / str(film.get('file') or f'{i + 1:02d}-{item["variant_id"]}.mp4')
            if path.resolve().parent != folder:
                raise ValueError('成片路径不在批次目录')
            if redo_variant and path.exists():
                path = folder / f'{i + 1:02d}-{item["variant_id"]}-{uuid.uuid4().hex[:12]}.mp4'
            if not redo_variant and path.exists() and film.get('sha256') != sha(path):
                raise ValueError('现有成片与记录指纹不符，不能覆盖')
            if not redo_variant and path.is_file() and film.get('sha256') == sha(path):
                if film.get('subtitle_file'):
                    caption_path=Path(film['subtitle_file'])
                    if caption_path.resolve() != path.with_suffix('.srt').resolve() or not caption_path.is_file() or sha(caption_path) != film.get('subtitle_sha256'):
                        raise ValueError('现有成片字幕文件缺失或指纹不符，不能复用')
                current_voice = True
                if film.get('voice'):
                    from render import require_current_voice
                    try: require_current_voice(film)
                    except (OSError, ValueError, KeyError, TypeError): current_voice = False
                else:
                    current_voice = False
                if current_voice:
                    if enforce_qc:
                        _, draft, _ = approved(db, item, cfg)
                        if on_stage: on_stage('质检')
                        if ensure_film_quality(film,path,draft,cfg):
                            with db: save_batch(db,batch)
                    reserved.extend(film.get('source_ranges') or [])
                    continue
                # Keep the previous bytes intact, including signed-off files.
                path = folder / f'{i + 1:02d}-{item["variant_id"]}-{uuid.uuid4().hex[:12]}.mp4'
            ref, draft, _ = approved(db, item, cfg)
            spoken = ref['v2'].get('kind') == 'spoken'
            identity = f'batch:{key}:{i}:{draft["id"]}:{script_hash(draft)}'
            with (rotation_lock() if spoken else nullcontext()), tempfile.TemporaryDirectory(dir=folder) as tmp:
                voice = rotation_voice(db, identity) if spoken else None
                result = render_one(db, ref, draft, cfg, Path(tmp), reserved, model, voice=voice, music_identity=identity, **({'enforce_qc': True, 'on_stage': on_stage, 'repair': repair} if enforce_qc else {}))
                with db:
                    db.execute('BEGIN IMMEDIATE')
                    approved(db, item, settings(db))
                    generated = Path(result['file'])
                    if generated.resolve().parent != Path(tmp).resolve() or sha(generated) != result['sha256']:
                        raise ValueError('生成文件与实测指纹不一致')
                    from render import require_current_voice
                    require_current_voice(result)
                    generated_subtitle = Path(result['subtitle_file']) if result.get('subtitle_file') else None
                    final_subtitle = path.with_suffix('.srt') if generated_subtitle else None
                    subtitle_sha = None
                    if generated_subtitle:
                        if generated_subtitle.resolve() != generated.with_suffix('.srt').resolve() or not generated_subtitle.is_file():
                            raise ValueError('生成字幕文件缺失或路径不符')
                        subtitle_sha = sha(generated_subtitle)
                        if result.get('subtitle_sha256') and subtitle_sha != result['subtitle_sha256']:
                            raise ValueError('生成字幕文件指纹不符')
                        if final_subtitle.exists() and sha(final_subtitle) != subtitle_sha:
                            raise ValueError('目标字幕已存在且内容不同，不能覆盖')
                        os.replace(generated_subtitle, final_subtitle)
                        if sha(final_subtitle) != subtitle_sha: raise ValueError('字幕文件移动后指纹不符')
                    os.replace(generated, path)
                    item['film'] = {'file':path.name, 'sha256':result['sha256'], 'seconds':result['seconds'],
                                    'voice':result['voice'], 'rendered_at':result['rendered_at'],
                                    'source_ranges':result['source_ranges'], 'audio': result.get('audio'),
                                    'audio_correlations': result.get('audio_correlations'), 'loudness': result.get('loudness'),
                                    'music_selection': result.get('music_selection'),
                                    'factory_manifest': result.get('factory_manifest'),
                                    'voice_evidence': result.get('voice_evidence'),
                                    'voice_evidence_sha256': result.get('voice_evidence_sha256'),
                                    'voice_identity': result.get('voice_identity'),
                                    'quality_check': result.get('quality_check'),
                                    'cues':result.get('cues'), 'subtitles':result.get('subtitles'), 'subtitle_file':str(final_subtitle) if final_subtitle else None, 'subtitle_sha256':subtitle_sha, 'shots':result.get('shots'),
                                    'bgm_enabled':cfg.get('bgm_enabled', True)}
                    if spoken and 'sound_effects_enabled' in result:
                        item['film']['sound_effects_enabled'] = result['sound_effects_enabled']
                    if spoken and result.get('footage_frame_required'):
                        item['film']['footage_frame_required'] = True
                    item['voice'] = result['voice']
                    if spoken:
                        rotation_commit(db, identity, voice)
                    save_batch(db, batch)
                reserved.extend(item['film']['source_ranges'])
        with db:
            db.execute('BEGIN IMMEDIATE')
            for item in batch['items']:
                approved(db, item, settings(db))
            # A completed rerender supersedes the old batch-level invalidation
            # only after every recorded film has current voice and matching QC.
            if batch.get('voice_status') == '需重做':
                from render import require_current_voice
                films = [item.get('film') or {} for item in batch['items']]
                for film in films:
                    require_current_voice(film)
                    qc = film.get('quality_check') or {}
                    if not qc.get('passed') or qc.get('sha256') != film.get('sha256'):
                        raise ValueError('重做成片缺少同文件的通过质检，不能更新音色状态')
                batch['voice_status'] = '当前'
                batch.pop('voice_reason', None)
            atomic(folder / '成片验收.json', json.dumps({'batch_id':key, 'name':batch['name'], 'films':batch['items']}, ensure_ascii=False, indent=2))
            if batch['status'] != '已送收件目录':
                batch['status'] = '已出片'
            save_batch(db, batch)
    return batch


def recheck_batch(db, key):
    """Recheck the same recorded film; do not rerender solely for missing QC."""
    batch=load_batch(db,key); folder=batch_folder(batch)
    with batch_lock(folder):
        batch=load_batch(db,key);cfg=settings(db)
        for item in batch['items']:
            _,draft,_=approved(db,item,cfg)
            film=item.get('film') or {};path=folder/str(film.get('file') or '')
            if not path.is_file() or sha(path)!=film.get('sha256'): raise ValueError('成片与验收指纹不符')
            ensure_film_quality(film,path,draft,cfg)
        with db: save_batch(db,batch)
        atomic(folder/'成片验收.json',json.dumps({'batch_id':key,'name':batch['name'],'films':batch['items']},ensure_ascii=False,indent=2))
    return batch


def handoff(db, key, *, only_index=None, single_name=None):
    from matching import excluded_factory_media
    if str(HERE.parent) not in sys.path:
        sys.path.insert(0, str(HERE.parent))
    import delivery

    batch = load_batch(db, key)
    folder = batch_folder(batch)
    if batch['status'] in ('已出片','已送收件目录'):
        from render import require_current_voice
        for item in batch['items']:
            if item.get('film'):
                require_enabled_voice(db, item['film'].get('voice'))
                require_current_voice(item['film'])
        manifest=folder/'成片验收.json'
        if not manifest.is_file(): raise ValueError('批次尚未完成出片验收')
        proof=json.loads(manifest.read_text('utf-8-sig'))
        if proof.get('batch_id')!=key or proof.get('films')!=batch['items']:
            raise ValueError('验收清单与当前批次不符')
        if any(not current_film_qc(item.get('film') or {}) for item in batch['items']):
            recheck_batch(db,key)
    with batch_lock(folder), db:
        db.execute('BEGIN IMMEDIATE')
        batch = load_batch(db, key)
        cfg = settings(db)
        manifest = folder / '成片验收.json'
        if batch['status'] not in ('已出片', '已送收件目录') or not manifest.is_file():
            raise ValueError('批次尚未完成出片验收')
        proof = json.loads(manifest.read_text('utf-8-sig'))
        if proof.get('batch_id') != key or proof.get('films') != batch['items']:
            raise ValueError('验收清单与当前批次不符')
        films = []
        if only_index is not None and not 0 <= only_index < len(batch['items']):
            raise ValueError('所选成片在批次中不存在')
        for i, item in enumerate(batch['items']):
            if only_index is not None and i != only_index:
                continue
            _, draft, _ = approved(db, item, cfg)
            from inbox_copy import require_active_approval
            require_active_approval(db, item['approval_id'])
            from publish_text import MANUAL, POLICY, validate
            existing = draft.get('publish_text') or {}
            has_current_copy = existing.get('origin') == MANUAL or existing.get('policy') == POLICY
            publish = validate(existing, cfg, script_hash(draft)) if has_current_copy else None
            film = item['film']
            from render import require_current_voice
            require_enabled_voice(db, film.get('voice'))
            require_current_voice(film)
            path = folder / film['file']
            if path.resolve().parent != folder or not path.is_file() or sha(path) != film['sha256']:
                raise ValueError('成片与验收指纹不符')
            if not current_film_qc(film):
                raise ValueError('成片缺少与当前文件绑定的通过质检')
            if any(excluded_factory_media(r['file'], r['parent']) or excluded_factory_media(r['file'], r['sha']) for r in film['source_ranges']):
                raise ValueError('成片使用的素材已退出可用范围')
            delivery.check_film(path, film['seconds'])
            safe_title = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', item['title']).strip(' .')[:60]
            name = single_name if only_index is not None and single_name else f'{key}_{i+1:02d}_{safe_title}.mp4'
            films.append((i, path, name, film, publish))
        ledger = delivery.open_ledger(Path(os.environ.get('MIXCUT_CONTENT_LEDGER') or DATA.parent / '交付记录.sqlite3'))
        try:
            for i, path, name, film, publish in films:
                with redirect_stdout(io.StringIO()):
                    delivery.handoff(ledger, 'factory', f'content:{key}:{i}', path, name,
                                     expected_hash=film['sha256'], duration=film['seconds'], publish_text=publish, approval_id=batch['items'][i]['approval_id'], voice_proof=film)
        finally:
            ledger.close()
        if only_index is None or len(batch['items']) == 1:
            batch['status'] = '已送收件目录'
            save_batch(db, batch)
    return batch

