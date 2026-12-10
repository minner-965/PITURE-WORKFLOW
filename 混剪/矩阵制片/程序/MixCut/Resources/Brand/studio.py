"""Line-delimited JSON bridge used by the native MixCut content production page."""

import json
import copy
from contextlib import ExitStack, nullcontext
import hashlib
import os
from pathlib import Path
import sys
from benchmarks import VIDEO, extract, import_video, timeline, validate_template
from benchmark_template import from_editor
from downloads import fetch, profile
from matching import catalog, import_owned, report
from model import Model
from compliance import local_check, stage_policy
import v2_batches
from store import DATA, atomic, connect, dump, load_ref, policy_key, save_ref, save_settings, settings, sync_creative_plans, configured_voices, production_voice, sha as file_sha

AVAILABLE_REFERENCE_WHERE = "COALESCE(json_extract(data,'$.scope_status'),'') NOT IN ('包装类','AI生成','非工厂场景','非四剂型','异业','食品用途待核','待逐镜核验') AND COALESCE(json_extract(data,'$.reference_purpose'),'') != '补镜'"


def reference_filter(source=None, submitter=None):
    where = AVAILABLE_REFERENCE_WHERE
    args = []
    if source:
        where += " AND COALESCE(NULLIF(json_extract(data,'$.submission_source'),''),'MixCut') = ?"
        args.append(source.strip())
    if submitter:
        where += " AND (instr(lower(COALESCE(json_extract(data,'$.submitter'),'')), lower(?)) > 0 OR instr(lower(COALESCE(json_extract(data,'$.submitter_id'),'')), lower(?)) > 0)"
        args.extend([submitter.strip(), submitter.strip()])
    return where, args


def state(db, selected=None, source=None, submitter=None):
    from render import load_voice_registry
    cfg = settings(db)
    library = []
    where, args = reference_filter(source, submitter)
    for row in db.execute("""SELECT id,title,rev,json_extract(data,'$.duration') d,json_extract(data,'$.status') status,
                                 json_extract(data,'$.thumbnail') thumbnail,json_extract(data,'$.meta.platform') platform,
                                 json_extract(data,'$.meta.likes') likes, json_extract(data,'$.v2.stage') stage,
                                 json_extract(data,'$.v2.stage_reason') stage_reason,
                                 COALESCE(NULLIF(json_extract(data,'$.submission_source'),''),'MixCut') submission_source,
                                 COALESCE(json_extract(data,'$.submitter'),'') submitter,
                                 COALESCE(json_extract(data,'$.submitter_id'),'') submitter_id,
                                 COALESCE(json_extract(data,'$.submission_kind'),'') submission_kind,
                                 json_type(data,'$.template')='object' has_template FROM refs WHERE """ + where + " ORDER BY rowid DESC", args):
        library.append(dict(row))
    ref = load_ref(db, selected) if selected else None
    if ref:
        from v2_generation import classify, source_opening
        if ref.get("v2"):
            from v2_generation import company_ending_issue
            for variant in ref["v2"].get("variants", []):
                if ref["v2"].get("kind") != "fixed":
                    variant["source_hook"] = source_opening(ref["v2"].get("source_text", ""))
                variant["ending_issue"] = company_ending_issue(variant, ref["v2"].get("kind"), ref["v2"].get("source_text", ""), cfg, ref, ref["v2"].get("style", "faithful"))
        ref["v2_detection"] = dict(zip(("kind", "evidence"), classify(ref)))
        if ref.get("template") and not ref.get("structure"):
            try:
                # Project a copy: never change an editor's annotations or invalidate downstream work.
                draft = timeline(ref, copy.deepcopy(ref["template"]))
                avg = round(ref["duration"] / (len(ref.get("cuts", [])) + 1), 6)
                structure = from_editor(draft, ref["duration"], avg)
            except (KeyError, TypeError, ValueError, ZeroDivisionError, OverflowError) as exc:
                ref["structure_migration_error"] = str(exc)
                ref["status"] = str(ref.get("status") or "") + "（旧模板不完整，请重新提取）"
            else:
                ref["structure"] = structure
                save_ref(db, ref)  # Optimistic revision check; no model invocation.
    try:
        voices = [{"name": name, "version": entry["version"], "tempo": entry["tempo"],
                   "voice_file": entry.get("voice_file"), "voice_sha256": entry.get("voice_sha256")}
                  for name, entry in load_voice_registry().items() if name in configured_voices(db)]
        voice_error = ""
    except (OSError, ValueError, KeyError) as exc:
        voices = []
        voice_error = "音色登记读取失败：" + str(exc)
    from stages import skill_stages, skill_text
    from feishu_studio import decorate
    decorate(db, ref)
    stages = skill_stages(skill_text())
    return {"settings": cfg, "policy_key": policy_key(cfg), "library": library, "ref": ref,
            "script_stages": [{"id":key,"name":name} for key,name in stages.items()],
            "inbox": str(DATA / "benchmark_inbox"), "voice_rotation": v2_batches.voice_rotation(db),
            "voices": voices, "voice_error": voice_error}


def save_with_policy(db, ref, expected, before_save=None):
    """Serialize settings updates with the final policy check and reference save."""
    try:
        db.execute("BEGIN IMMEDIATE")
        if policy_key(settings(db)) != expected:
            raise ValueError("品牌资料或词库已更新，请刷新后继续；已有文案需按当前资料复审")
        if before_save:
            before_save()
        save_ref(db, ref)
    except Exception:
        db.rollback()
        raise


def transcribe_reference(ref):
    from benchmarks import cues_for, suspect_transcript
    draft = dict(ref)
    draft.pop("cues", None)
    draft.pop("transcript_source", None)
    if os.environ.get("MIXCUT_CONTENT_NATIVE_MEDIA") == "1":
        if not ref.get("audio"):
            raise ValueError("原片没有音轨，请核对画面字幕或粘贴原文")
        from model import progress
        progress("正在提取 Whisper 口播，请稍候")
        request = {"id": ref["id"], "path": ref["path"], "duration": ref["duration"], "transcribe": True}
        print(dump({"benchmark_media": request}), flush=True)
        media_result = json.loads(sys.stdin.readline())
        if "error" in media_result:
            raise ValueError(media_result["error"])
        cues, cuts, source = media_result["cues"], media_result["cuts"], "MixCut Whisper"
    else:
        cues, cuts, source = cues_for(draft)
    reason = suspect_transcript(cues)
    if reason or not cues:
        raise ValueError("未获得可信口播转写，请核对原片字幕或粘贴原文：" + (reason or "未识别到内容"))
    ref.update(cues=cues, cuts=cuts, transcript_source=source)


def dispatch(db, p, model, *, resumed=False):
    from writing_model import WritingWaitError
    try:
        return execute(db, p, model)
    except WritingWaitError as error:
        if resumed or p.get('action') not in ('v2-generate', 'v2-rewrite', 'v2-publish-generate', 'v2-edit', 'extract'):
            raise
        import writing_jobs
        queued = writing_jobs.defer(db, p, error)
        return {**state(db, p.get('ref_id') or p.get('id')), **queued}


def execute(db, p, model):
    op = p["action"]
    if op in ("v2-settings-list", "v2-settings-check", "v2-settings-set"):
        import runtime_paths
        if op == "v2-settings-list":
            return runtime_paths.list_paths()
        if op == "v2-settings-check":
            return runtime_paths.check_paths()
        return runtime_paths.set_path(p.get("key"), p.get("value"))
    if op in {"v2-approve", "v2-batch-create", "v2-batch-render", "v2-batch-handoff", "v2-render",
              "v2-pipeline-enqueue", "v2-material-verify", "v2-material-batch", "v2-material-resume"}:
        from script_pipeline import colleague_workstation
        if colleague_workstation():
            raise ValueError("同事模式仅可制作本人在飞书通过的工厂口播；请从文案出片队列制作。")
    if op.startswith('v2-feishu-'):
        from feishu_studio import dispatch as feishu_dispatch
        return feishu_dispatch(db,p)
    if op == 'v2-writing-resume':
        from writing_jobs import resume
        return resume(db, lambda request: dispatch(db, request, model, resumed=True))
    if op == 'v2-writing-status':
        from writing_jobs import list_jobs
        return {'jobs':list_jobs(db)}
    if op == 'v2-writing-settings':
        from store import set_writing_provider
        return {'writing_provider':set_writing_provider(db, p['provider']) if 'provider' in p else settings(db)['writing_provider']}
    if op.startswith('v2-pipeline-'):
        import script_pipeline as pipeline
        if op == 'v2-pipeline-status': return pipeline.status(db)
        if op == 'v2-pipeline-toggle': return pipeline.toggle(db, p.get('enabled'))
        if op == 'v2-pipeline-step':
            return pipeline.step(db, model, review_task_id=p.get('review_task_id'),
                                 approved_task_id=p.get('approved_task_id'), app_secret=p.get('app_secret') or '')
        if op == 'v2-pipeline-enqueue': return pipeline.enqueue_existing(db, p.get('ref_id'), p.get('variant_id'), p.get('approval_id'))
        if op == 'v2-pipeline-action': return pipeline.action(db, p.get('task_id'), p.get('operation'))
        if op == 'v2-pipeline-retracted': return pipeline.retracted(db, p.get('task_id'))
        raise ValueError('未知自动制片操作')
    if op in ('v2-approve','v2-reject','v2-edit','v2-stage','v2-generate','v2-rewrite'):
        import script_pipeline as pipeline
        pipeline.ensure(db)
        db.commit()
    if op.startswith("v2-music-"):
        from music_actions import dispatch as music_dispatch
        return music_dispatch(db, p)
    if op == "v2-owned-discover":
        from visual_index import discover_owned
        return {"added": discover_owned(db, settings(db))}
    key = p.get("ref_id") or p.get("id")
    variant_id = p.get("variant_id") or p.get("variant")
    cfg = settings(db)
    if op in ('fetch', 'import', 'extract'):
        from model import BenchmarkWriter
        model = BenchmarkWriter(cfg, model)
    expected_policy = policy_key(cfg)
    if op.startswith("v2-") and p.get("policy_key") is not None:
        if p["policy_key"] != expected_policy:
            raise ValueError("品牌资料或词库已更新，请刷新后确认")
    extra = {}
    if op == "v2-material-alerts":
        from material_search import claim_verification_events, verification_status
        notifications = claim_verification_events() if p.get("claim") is True else []
        return {"notifications": notifications, "pending": verification_status()}
    if op == "v2-material-verify":
        from material_search import open_verification_window
        return open_verification_window(p.get("platform"))
    if op == "v2-material-refresh":
        from visual_index import refresh_assets
        result = refresh_assets(db, cfg)
        try:
            from reference_library import refresh_hook
            reference = refresh_hook()
        except Exception as error:  # the footage refresh result stands on its own
            reference = {"error": str(error)}
        return {**result, "reference_scripts": reference} if isinstance(result, dict) else result
    if op.startswith("v2-reflib-"):
        import reference_library as reflib
        from model import progress
        if op == "v2-reflib-scan":
            return reflib.scan(progress)
        if op == "v2-reflib-status":
            return reflib.status()
        if op == "v2-reflib-start":
            return {"worker_started": reflib.start_worker(), **reflib.status()}
        if op == "v2-reflib-transcribe":
            return {"transcribed": reflib.transcribe_pending(limit=p.get("limit"), progress=progress)}
        if op == "v2-reflib-tag":
            return {"tagged": reflib.tag_pending(limit=p.get("limit"), progress=progress)}
        if op == "v2-reflib-pick":
            return {"references": [{k: v for k, v in r.items() if k != "cues"} for r in
                                   reflib.pick(p.get("stage"), p.get("question") or "", int(p.get("count") or 3))]}
        if op == "v2-reflib-write":
            from script_pipeline import colleague_workstation
            if colleague_workstation():
                raise ValueError("同事模式不从参考文案库自动写稿")
            return reflib.write(p.get("stage"), int(p.get("count") or 1), p.get("question") or "",
                                send_feishu=p.get("send_feishu") is True, progress=progress)
        raise ValueError("未知参考文案库操作")
    if op == "v2-material-batch":
        from factory_replenish import replenish_batch
        from model import progress
        return replenish_batch(keywords=p.get("keywords") or (), links=p.get("links") or (),
            keyword_document=p.get("keyword_document") is True,
            job_id=p.get("job_id"), on_progress=progress)
    if op == "v2-material-smoke":
        from factory_replenish import smoke_test
        from model import progress
        return smoke_test(on_progress=progress)
    if op == "v2-material-resume":
        from factory_replenish import resume_manual_batches
        return resume_manual_batches() or {"worked": False}
    if op == "v2-check-sync":
        from check_sync import audit
        from store import ROOT
        return audit(Path(os.environ.get("MIXCUT_MATRIX_WORKSPACE", ROOT)), p.get("install"), p.get("build"), full=bool(p.get("full")))
    if op == "v2-production-music":
        from store import set_background_music
        set_background_music(db, p.get("enabled"))
        return state(db, key)
    if op == "v2-production-effects":
        from store import sound_effects_enabled, set_sound_effects
        if "enabled" in p:
            set_sound_effects(db, p["enabled"])
            if p.get("include_state"):
                return state(db, key)
        return {"sound_effects_enabled": sound_effects_enabled(db)}
    if op == "v2-voice-preview":
        from render import Speech
        if p.get("voice") not in configured_voices(db):
            raise ValueError("音色未启用")
        with ExitStack() as stack:
            path = Speech(stack).record(p.get("voice"), "香港万物荟保健食品工厂。")
        return {"audio_file": str(path)}
    if op == 'reference-scope':
        item = load_ref(db, key)
        if p.get('rev') != item['rev']:
            raise ValueError('内容已更新，请刷新后操作')
        scope = p.get('scope')
        if scope not in ('异业', '食品用途待核', '包装类', 'AI生成', '非工厂场景', '非四剂型', '待逐镜核验'):
            raise ValueError('来源范围无效')
        original_path=Path(item['path'])
        evidence_path=original_path if original_path.is_file() else Path(str(p.get('evidence_file') or ''))
        expected_sha=str(p.get('sha256') or '').lower()
        if not evidence_path.is_file() or hashlib.sha256(evidence_path.read_bytes()).hexdigest() != expected_sha or (evidence_path!=original_path and expected_sha!=item['id'].lower()):
            raise ValueError('原片 SHA 不匹配')
        reason = str(p.get('reason') or '').strip()
        if not reason:
            raise ValueError('请提供范围判断依据')
        item['scope_status'] = scope
        item['scope_reason'] = reason
        save_ref(db, item)
        return {'id':key, 'rev':item['rev'], 'scope_status':scope}
    if op == 'reference-purpose':
        item = load_ref(db, key)
        if p.get('rev') != item['rev']:
            raise ValueError('内容已更新，请刷新后操作')
        purpose = p.get('purpose')
        if purpose not in ('补镜', '对标及补镜', '真实对标'):
            raise ValueError('来源用途无效')
        if hashlib.sha256(Path(item['path']).read_bytes()).hexdigest() != str(p.get('sha256') or '').lower():
            raise ValueError('原片 SHA 不匹配')
        if purpose == '补镜' and (item.get('v2') or {}).get('variants'):
            raise ValueError('已有真实稿件，请保留为双用途')
        evidence = str(p.get('evidence') or '').strip()
        if not evidence:
            raise ValueError('请提供用途核对依据')
        item['reference_purpose'] = purpose
        item['reference_purpose_evidence'] = evidence
        save_ref(db, item)
        return {'id':key, 'rev':item['rev'], 'reference_purpose':purpose}
    if op == 'creative-withdraw':
        from feishu_studio import withdraw_variant
        if p.get('kind') != 'variant':
            raise ValueError('稿件类型无效')
        if p.get('rev') is None:
            raise ValueError('内容已更新，请刷新后操作')
        result = withdraw_variant(db,key,p.get('draft_id'),p.get('reason'),'本地','',
                                  rev=p.get('rev'),sha256=p.get('sha256') or '')
        if result['frozen']:
            raise ValueError('作品已发布或正在提交，原版本和回执保留，请人工处理')
        return {'id':key, 'rev':result['rev'], 'draft_id':p.get('draft_id'),
                'sha256':result['sha256'], 'batch_status':'withdrawn'}
    if op == 'creative-library':
        from benchmarks import suspect_transcript
        from v2_generation import classify, review_text
        entries = []
        for key_row in db.execute('SELECT id FROM refs WHERE ' + AVAILABLE_REFERENCE_WHERE + ' ORDER BY rowid DESC').fetchall():
            item = load_ref(db, key_row[0])
            v2 = item.get('v2') or {}
            cues = item.get('cues') or []
            visual_only = item.get('source_kind') == 'silent' and not item.get('screen_text')
            source = '' if visual_only else ((v2.get('source_text') or '').strip() or str(item.get('screen_text') or '').strip() or '\n'.join(str(c.get('text', '')) for c in cues if c.get('text')).strip())
            suspicious = '幻觉' in str(item.get('transcript_source') or '') or (bool(cues) and bool(suspect_transcript(cues)))
            screen_source = bool(item.get('screen_text') and source == item['screen_text'].strip())
            status = ('画面固定文字' if item.get('source_kind') == 'fixed' else '画面字幕') if screen_source else ('纯画面' if item.get('source_kind') == 'silent' and not source else ('疑似幻觉' if suspicious else ('待核转写' if source and 'Whisper' in str(item.get('transcript_source') or '') else ('已提供' if source else '缺原文'))))
            variants = []
            for variant in v2.get('variants') or []:
                row = dict(variant)
                review = row.get('review') or {}
                text = review_text({'title_lines':row.get('title_lines') or [], 'lines':row.get('lines') or [], 'shots':row.get('shots') or []})
                blocked = review.get('level') == 'block' or any(hit.get('level') == 'block' for hit in local_check(text, stage_policy(cfg)['rules'], cfg))
                if blocked: level = 'block'
                elif not review: level = '未审核'
                elif review.get('policy') != expected_policy or review.get('text_hash') != hashlib.sha256(text.encode('utf8')).hexdigest(): level = '需复审'
                else: level = review.get('level') if review.get('level') in ('pass','warn','block') else '未审核'
                row['effective_review_level'] = level
                quality = row.get('quality_review') or {}
                if level == 'block': row['effective_quality_status'] = '阻止制作'
                elif status == '疑似幻觉' and not row.get('source_basis'): row['effective_quality_status'] = '来源待核'
                elif quality.get('text_hash') == hashlib.sha256(text.encode('utf8')).hexdigest(): row['effective_quality_status'] = quality.get('status') or '待人工审阅'
                else: row['effective_quality_status'] = '待人工审阅'
                variants.append(row)
            entries.append({'id':item['id'], 'rev':item['rev'], 'title':item.get('title', ''),
                            'status':item.get('status', ''), 'source_text':source, 'source_status':status,
                            'kind':v2.get('kind') or item.get('source_kind') or classify(item)[0] or 'unknown',
                            'reference_kind':item.get('source_kind') or classify(item)[0] or 'unknown',
                            'has_audio':bool(item.get('audio')),
                            'scope_status':item.get('scope_status', ''), 'scope_reason':item.get('scope_reason', ''),
                            'screen_evidence':item.get('screen_evidence') or {}, 'verified_screen_facts':item.get('verified_screen_facts') or {},
                            'transcript_source':item.get('transcript_source', ''),
                            'stage':v2.get('stage'), 'stage_reason':v2.get('stage_reason'), 'variants':variants})
        return {'v2_library':entries}
    if op == 'creative-extract-source':
        from benchmarks import read_srt, suspect_transcript
        item = load_ref(db, key)
        if p.get('rev') != item['rev']:
            raise ValueError('内容已更新，请刷新后操作')
        if item.get('screen_text') or (item.get('v2') or {}).get('source_text') or any(c.get('text') for c in item.get('cues', [])):
            return {**state(db, key), 'batch_status':'skipped_existing'}
        subtitle = Path(item['path']).parent / 'captions.srt'
        if subtitle.is_file():
            cues = read_srt(subtitle, item['duration'])
            reason = suspect_transcript(cues)
            if not cues or reason:
                raise ValueError('字幕需人工核对：' + (reason or '字幕为空'))
            item.update(cues=cues, transcript_source='已有字幕文件，待核对')
            if not item.get('audio'): item['source_kind'] = 'subtitles'
            save_ref(db, item)
            return {**state(db, key), 'batch_status':'extracted_subtitles'}
        if not item.get('audio'):
            return {**state(db, key), 'batch_status':'needs_screen_review', 'message':'无音轨且无外挂字幕；请核对画面文字或标记纯画面'}
        result = dispatch(db, {**p, 'action':'v2-transcribe'}, model)
        return {**result, 'batch_status':'extracted_audio'}
    if op == 'creative-ocr-candidates':
        import zipfile
        from source_ocr import workspace_root
        item = load_ref(db, key)
        archive = workspace_root() / 'WHFactory/project/work/mixcut-windows-main/docs/验收/05-53条原片逐帧OCR原始证据-20261130.zip'
        if archive.is_file():
            with zipfile.ZipFile(archive) as z:
                try:
                    evidence = json.loads(z.read(key + '.json').decode('utf-8-sig'))
                    return {'id':item['id'], 'ocr_candidates':evidence.get('frames', []), 'message':'OCR候选含误识别及水印，须对照原片人工核对'}
                except KeyError:
                    pass
        from source_ocr import candidates
        from model import progress
        progress('正在抽取少量画面并识别文字候选')
        try: frames = candidates(item)
        except (OSError, ImportError, RuntimeError, ValueError) as exc:
            return {'id':key, 'ocr_candidates':[], 'message':'本机OCR不可用，请人工查看原片：' + str(exc)}
        return {'id':key, 'ocr_candidates':frames, 'message':'按目标时间抽帧的OCR候选，时间为近似值；可能含水印或误识别，须对照原片人工核对'}
    if op == 'creative-save-screen-text':
        item = load_ref(db, key)
        if p.get('rev') != item['rev']:
            raise ValueError('内容已更新，请刷新后操作')
        text = str(p.get('text') or '').strip()
        kind = p.get('kind')
        if not text or kind not in ('subtitles','fixed'):
            raise ValueError('请填写人工核对的画面文字并选择叙述字幕或固定标题')
        if item.get('screen_text') and item['screen_text'].strip() != text:
            raise ValueError('已有保存的画面文字，请先核对，不能直接覆盖')
        item['screen_text'] = text
        item['source_kind'] = kind
        item['screen_evidence'] = {'method':'用户人工核对画面文字，非口播转写', 'seconds':p.get('seconds') or []}
        save_ref(db, item)
        return {**state(db, key), 'batch_status':'saved_screen_text'}
    if op == 'creative-mark-silent':
        item = load_ref(db, key)
        if p.get('rev') != item['rev']:
            raise ValueError('内容已更新，请刷新后操作')
        if item.get('screen_text') or (item.get('v2') or {}).get('source_text') or any(c.get('text') for c in item.get('cues', [])):
            raise ValueError('已有文字记录，请先核对，不能标为纯画面')
        item['source_kind'] = 'silent'
        item['screen_evidence'] = {'method':'用户人工确认纯画面，无可用叙述或固定标题', 'seconds':p.get('seconds') or []}
        save_ref(db, item)
        return {**state(db, key), 'batch_status':'marked_silent'}
    if op == 'creative-append':
        from benchmarks import suspect_transcript
        item = load_ref(db, key)
        if item.get('reference_purpose') == '补镜':
            raise ValueError('该来源仅用于补镜，请先核实用途并明确标为真实对标后再生成')
        if p.get('rev') != item['rev']:
            raise ValueError('内容已更新，请刷新后操作')
        if item.get('scope_status') in ('包装类', 'AI生成', '非工厂场景', '非四剂型', '待逐镜核验'):
            raise ValueError('该来源已移出工厂选题范围')
        if item.get('scope_status') in ('异业','食品用途待核') and not p.get('scope_confirmed'):
            raise ValueError('该来源不适宜自动生成工厂稿：' + (item.get('scope_reason') or '需先确认来源适用范围'))
        existing = item.get('v2') or {}
        if existing.get('variants') and not p.get('append_existing'):
            return {**state(db, key), 'batch_status':'skipped_existing'}
        cues = item.get('cues') or []
        supplied = str(p.get('source_text') or '').strip()
        visual_only = item.get('source_kind') == 'silent' and not item.get('screen_text') and bool((item.get('verified_screen_facts') or {}).get('facts'))
        source = ('参考画面观察：' + '；'.join(str(x.get('text','')) for x in item['verified_screen_facts']['facts'])) if visual_only else (supplied or (existing.get('source_text') or '').strip() or str(item.get('screen_text') or '').strip() or '\n'.join(str(c.get('text', '')) for c in cues if c.get('text')).strip())
        if not source:
            raise ValueError('缺少原文，请先提取并核对或填写原文')
        screen_confirmed = bool(item.get('screen_text') and source == item['screen_text'].strip() and item.get('screen_evidence', {}).get('method') == '用户人工核对画面文字，非口播转写')
        verified_facts = (item.get('verified_screen_facts') or {}).get('facts') or []
        if not (p.get('source_confirmed') or screen_confirmed or verified_facts) and ('幻觉' in str(item.get('transcript_source') or '') or (cues and suspect_transcript(cues))):
            raise ValueError('原文疑似识别幻觉，请先核对原片并填写原文')
        if p.get('kind') not in ('spoken', 'subtitles'):
            raise ValueError('请先核对原片并选择口播或字幕片型')
        if existing.get('variants') and (existing.get('kind') != p.get('kind') or existing.get('style','faithful') != 'creative' or (existing.get('source_text') or '').strip() != source):
            raise ValueError('已有稿件的片型或原文不同，请先核对，不能混入同一组')
        old_ids = {v['id'] for v in existing.get('variants', [])}
        basis = '用户确认' if p.get('source_confirmed') else ('画面文字' if screen_confirmed else ('独立核对画面事实' if verified_facts else ''))
        request = {**p, 'action':'v2-generate', 'replace':True, 'append_existing':bool(existing.get('variants')), 'style':'creative', 'source_text':source, 'source_unverified':not bool(p.get('source_confirmed') or screen_confirmed), 'safe_source':True, 'source_origin':'visual' if visual_only else ('screen' if item.get('screen_text') and source == item['screen_text'].strip() else ''), 'source_basis':basis}
        result = dispatch(db, request, model)
        added = [v['id'] for v in ((result.get('ref') or {}).get('v2') or {}).get('variants', []) if v['id'] not in old_ids]
        requested = int(p.get('count', 3))
        return {**result, 'batch_status':'generated' if len(added) == requested else 'partial', 'added_variant_ids':added,
                'requested_count':requested, 'generated_count':len(added),
                'message':result.get('message') or (f'请求 {requested} 稿，实际生成 {len(added)} 稿；请查看已保留稿件。' if len(added) != requested else '')}
    if op == "v2-export-scripts":
        return v2_batches.export_scripts(db, p.get("ref_ids") or ([key] if key else []), p.get("output_path"))
    if op == "v2-batch-list":
        return {"batches": v2_batches.list_batches(db), "voice_rotation": v2_batches.voice_rotation(db)}
    if op == "v2-batch-create":
        batch = v2_batches.create_batch(db, p.get("name"), p.get("items"))
        return {"batch": batch, "message": "已按整篇通过稿组批"}
    if op in ("v2-batch-render", "v2-batch-handoff"):
        if op == "v2-batch-render":
            batch = v2_batches.render(db, p.get("batch_id"), model, redo_variant=p.get("redo_variant"), enforce_qc=True)
        else:
            batch = v2_batches.handoff(db, p.get("batch_id"))
        return {"batch": batch, "folder": batch["output_dir"], "message": batch["status"], "voice_rotation": v2_batches.voice_rotation(db)}
    if op == "list":
        source, submitter = p.get('source'), p.get('submitter')
        where, args = reference_filter(source, submitter)
        if not key:
            latest = db.execute("SELECT id FROM refs WHERE " + where + " ORDER BY rowid DESC LIMIT 1", args).fetchone()
            key = latest[0] if latest else None
        return state(db, key, source, submitter)
    if op == "settings":
        save_settings(db, p["settings"])
    elif op in ("test", "local-test"):
        from brand_studio import sample
        extra["review"] = sample(p["text"], cfg, model if op == "test" else None, p.get("preview"))
    elif op == "factory-replenish":
        from factory_replenish import replenish, register_reviewed
        if p.get('review_file'):
            return register_reviewed(p['review_file'])
        return replenish(p.get('keywords') or [], int(p.get('limit') or 3),
                         exclude_source_ids=p.get('exclude_source_ids') or [],
                         selected_items=p.get('selected_items') or None,
                         existing_quarantine=p.get('existing_quarantine') or None,
                         shot_names=p.get('shot_names') or None)
    elif op == "inventory":
        extra["report"] = report([], catalog(db, cfg), cfg)
        atomic(DATA / "自有素材库存清单.md", extra["report"])
    elif op == "owned":
        extra["results"] = import_owned(db, p["paths"], p["group"], p.get("hint", ""), cfg)
        extra["report"] = report([], catalog(db, cfg), cfg)
        atomic(DATA / "自有素材库存清单.md", extra["report"])
    elif op == "login":
        extra["message"] = profile("login", p["platform"])
    elif op == "fetch":
        results = fetch(db, p["text"], cfg, lambda ref: extract(db, ref, model))
        extra["results"] = results
        key = next((x["id"] for x in results if x.get("id")), key)
    elif op == "import":
        files = []
        (DATA / "benchmark_inbox").mkdir(parents=True, exist_ok=True)
        for item in p.get("paths") or [str(DATA / "benchmark_inbox")]:
            path = Path(item)
            if path.is_dir():
                files.extend(sorted(f for f in path.iterdir() if f.is_file() and f.suffix.lower() in VIDEO))
            else:
                files.append(path)
        if not files:
            raise ValueError("文件夹里没有可导入的视频")
        results = []
        for n, file in enumerate(files, 1):
            try:
                from model import progress
                progress(f"导入对标 {n}/{len(files)} · {file.name}")
                supplied = {k: v for k, v in p.get("meta", {}).items() if v is not None and str(v).strip()}
                meta = (
                    json.loads(file.with_suffix(".json").read_text("utf-8-sig"))
                    if file.with_suffix(".json").exists()
                    else {}
                )
                from matching import excluded_factory_media
                from store import sha
                if excluded_factory_media(file, sha(file), source_title=str(supplied.get('title') or meta.get('title') or '')):
                    raise ValueError('该视频不在食品工厂选题范围')
                ref, new = import_video(db, file, {**meta, **supplied})
                key = ref["id"]
                reason = "内容已存在"
                if new or not ref.get("template"):
                    try:
                        extract(db, ref, model)
                        reason = "已导入并生成模板" if new else "原片已在库，已补齐模板"
                    except Exception as exc:
                        from writing_model import WritingWaitError
                        if isinstance(exc, WritingWaitError):
                            import writing_jobs
                            queued = writing_jobs.defer(db, {'action':'extract','id':key,'rev':ref['rev']}, exc)
                            reason = queued['message']
                        else:
                            reason = "对标原片已保存，分析待重试：" + str(exc)
                        current = load_ref(db, key)
                        if not isinstance(exc, WritingWaitError) and current["rev"] == ref["rev"] and not current.get("template"):
                            current["status"] = "分析待重试"
                            save_ref(db, current)
                results.append(
                    {
                        "url": str(file),
                        "status": "成功" if new else "跳过",
                        "id": key, "reason": reason,
                    }
                )
            except (OSError, ValueError, TypeError) as exc:
                results.append({"url": str(file), "status": "失败", "reason": str(exc)})
        extra["results"] = results
    else:
        ref = load_ref(db, key)
        if p.get("rev") != ref["rev"]:
            raise ValueError("内容已更新，请刷新后操作")
        if op == "extract":
            extract(db, ref, model, p.get("subtitle"))
        elif op == "template":
            t = p["template"]
            validate_template(t, ref["duration"])
            timeline(ref, t)
            avg = round(ref["duration"] / (len(ref.get("cuts", [])) + 1), 6)
            structure = from_editor(t, ref["duration"], avg)
            ref.update(template=t, structure=structure, status="已校正模板")
            save_ref(db, ref)
        elif op == "v2-transcribe":
            transcribe_reference(ref)
            save_ref(db, ref)
        elif op == "v2-stage":
            from stages import skill_stages, skill_text
            STAGES = skill_stages(skill_text())
            stage = p.get("stage")
            if stage not in STAGES:
                raise ValueError("请选择列表中的有效环节")
            v2 = ref.setdefault("v2", {})
            changed = stage != v2.get("stage")
            if changed:
                from feishu_studio import has_linked_variants
                if has_linked_variants(db,ref['id']):
                    raise ValueError('这组稿件已关联飞书，不能更换环节并移除原稿件编号')
                if v2.get('stage') == 'customs' and v2.get('variants'):
                    from datetime import datetime, timezone
                    archived_at = datetime.now(timezone.utc).isoformat()
                    for draft in v2['variants']:
                        digest = hashlib.sha256(json.dumps(draft, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf8')).hexdigest()
                        ref.setdefault('withdrawn_creative', []).append({'kind':'variant', 'sha256':digest,
                            'reason':'历史清关环节停用，改选合法环节时保留原稿',
                            'withdrawn_at':archived_at, 'draft':copy.deepcopy(draft)})
                for field in ("variants", "creative_plans", "generation_note"):
                    v2.pop(field, None)
            v2.update(stage=stage, stage_reason=str(p.get("reason") or "人工选择" + STAGES[stage]), stage_manual=True)
            v2.setdefault("variants", [])
            save_with_policy(db, ref, expected_policy, lambda: pipeline.invalidate_stale(db, ref))
            pipeline.refresh(db, ref_id=ref['id'])
            extra["message"] = "已改环节，请重新生成" if changed else "已确认环节"
        elif op in ("v2-generate", "v2-rewrite"):
            from v2_generation import generate, review_text
            v2_batches.check_scope(ref)
            previous = ref.get("v2") or {}
            if previous.get('stage') == 'customs':
                raise ValueError('清关环节已停用，历史稿可读取或撤下，不能续写或重写')
            current = previous.get("variants") or []
            rewrite = v2_batches.find_variant(ref, variant_id) if op == "v2-rewrite" else None
            if rewrite:
                from feishu_studio import payload as feishu_payload
                if feishu_payload(db, ref, rewrite).get('frozen'):
                    raise ValueError('作品已发布或正在提交，原稿不得重写覆盖')
            if current and not (rewrite or p.get("replace") or p.get("append_existing")):
                raise ValueError("已有保存的稿件，请确认是否重新生成")
            source = (str(p.get("source_text") or "").strip() or previous.get("source_text")
                      or ref.get("screen_text") or "\n".join(str(c.get("text") or "") for c in ref.get("cues", [])))
            if not str(source or "").strip() and ref.get("audio"):
                transcribe_reference(ref)
                source = "\n".join(str(c.get("text") or "") for c in ref["cues"])
                p = {**p, "source_unverified":True}
            kind = p.get("kind") or previous.get("kind") or "spoken"
            previous_group = dict(previous)
            if rewrite:
                previous_group["variants"] = [v for v in current if v["id"] != variant_id]
            elif not p.get("append_existing"):
                previous_group["variants"] = []
            if not rewrite and not p.get('append_existing') and p.get('replace') and any(v.get('approval') or v.get('status') != '待审批' for v in current):
                raise ValueError('本组包含已审批文案，请保留原稿并另行补写')
            if current and not rewrite and not p.get('append_existing') and p.get('replace'):
                from feishu_studio import has_linked_variants
                if has_linked_variants(db,ref['id']):
                    raise ValueError('这组稿件已关联飞书。请逐篇重写以沿用原稿件编号')
            from writing_model import open_writer
            with ExitStack() as writers:
                writer = open_writer(cfg)
                writers.callback(writer.close)
                result = generate(ref, cfg, writer, kind, source, 1 if rewrite else int(p.get("count", 3)),
                                  p.get("title_lines") or None, previous=previous_group, style="creative",
                                  safe_source=bool(p.get("safe_source")), source_verified=not p.get("source_unverified"),
                                  source_origin=p.get("source_origin") or "",
                                  stage_override=previous.get("stage") if previous.get("stage_manual") else p.get('stage'),
                                  rewrite_variant=rewrite)
                result['writing_model'] = dict(writer.metadata)
            if previous.get("stage_manual"):
                result.update(stage_manual=True, stage_reason=previous["stage_reason"])
            result["duration"] = min(60, float(ref.get("duration") or 50))
            for draft in result["variants"]:
                draft["status"] = "待审批"
                draft['writing_model'] = result['writing_model']
                draft['voice'] = production_voice(db)
                draft['focus'] = draft['title_lines'][0][:2]
                draft['duration'] = result['duration']
                if draft.get('review') is not None:
                    draft['review']['text_hash'] = v2_batches.text_hash(review_text(draft))
                if p.get("source_basis"):
                    draft["source_basis"] = p["source_basis"]
                if result["kind"] == "subtitles":
                    draft["duration"] = draft["estimated_seconds"]
            if p.get("source_unverified"):
                result["source_verification"] = "参考原文待核"
                for draft in result["variants"]:
                    review = draft.get("review") or {}
                    if review.get("level") == "pass":
                        review["level"] = "warn"
                    ai = review.setdefault("ai", {"risk_level":"warn", "issues":[]})
                    if ai.get("risk_level") == "pass":
                        ai["risk_level"] = "warn"
                    ai.setdefault("issues", []).append({"quote":draft["lines"][0],
                        "reason":"提取原文尚待逐字核对", "suggestion":"请对照原片口播或字幕后审批"})
                    draft["review"] = review
            if rewrite:
                replacements = result["variants"]
                if len(replacements) != 1 or result["stage"] != previous.get("stage"):
                    raise ValueError("重写未能生成同一环节的一篇完整稿，原稿已保留")
                replacement = replacements[0]
                replacement["id"] = rewrite["id"]
                result["variants"] = [replacement if v["id"] == variant_id else v for v in current]
            elif p.get("append_existing"):
                if previous.get("stage") and result["stage"] != previous["stage"]:
                    raise ValueError("补写稿的环节已变更，请重新生成整组")
                result["variants"] = [*current, *result["variants"]]
            sync_creative_plans(result)
            ref["v2"] = result
            current_ids = {old['id'] for old in current}
            # Rewrites retain their stable ID: register an unlinked rewrite and
            # let an existing Feishu job keep its row and detect the new content.
            new_drafts = ([replacement] if rewrite else
                          [v for v in result['variants'] if v['id'] not in current_ids])
            def update_generation_links():
                from feishu_studio import queue_generated
                pipeline.invalidate_stale(db, ref)
                queue_generated(db,ref,new_drafts)
            save_with_policy(db, ref, expected_policy, update_generation_links)
            pipeline.refresh(db, ref_id=ref['id'])
            extra["message"] = result.get("generation_note") or result["stage_reason"]
        elif op in ("v2-approve", "v2-reject"):
            variant = v2_batches.find_variant(ref, variant_id)
            if op == "v2-approve":
                from publish_text import edit
                if any((p.get('publish_text') or {}).values()):
                    fields=p['publish_text']
                    variant['publish_text']=edit(variant,cfg,fields.get('title',''),fields.get('description',''),fields.get('hashtags') or [])
                    variant.pop('publish_text_pending', None)
            v2_batches.decide(ref, variant, cfg, op == "v2-approve", p.get("reason", ""), p.get("expected_hash"))
            callback = (lambda: (pipeline.invalidate_stale(db, ref), pipeline.enqueue(db, ref, variant))) if op == 'v2-approve' else (lambda: pipeline.invalidate(db, ref['id'], variant_id))
            save_with_policy(db, ref, expected_policy, callback)
            pipeline.refresh(db, ref_id=ref['id'], variant_id=variant_id)
        elif op == 'v2-publish-generate':
            from publish_text import MANUAL, POLICY, for_variant
            variant = v2_batches.find_variant(ref, variant_id)
            if variant.get('status') != '待审批' or (variant.get('publish_text') or {}).get('origin') == MANUAL:
                raise ValueError('仅为待审批且未人工修改发布文字的稿件生成预览')
            try:
                variant['publish_text'] = for_variant(variant, cfg)
                variant.pop('publish_text_pending', None)
                extra['message'] = '已生成发布资料预览'
            except ValueError as error:
                if not str(error).startswith('发布资料待处理'):
                    raise
                variant.pop('publish_text', None)
                variant['publish_text_pending'] = {'policy':POLICY, 'source_script_hash':v2_batches.script_hash(variant), 'error':str(error)}
                extra['message'] = str(error)
            save_with_policy(db, ref, expected_policy)
        elif op == "v2-publish-edit":
            from publish_text import edit
            variant=v2_batches.find_variant(ref,variant_id)
            fields=p.get('publish_text') or {}
            variant['publish_text']=edit(variant,cfg,fields.get('title',''),fields.get('description',''),fields.get('hashtags') or [])
            variant.pop('publish_text_pending', None)
            save_with_policy(db,ref,expected_policy)
            extra['message']='发布文字已保存。' + ' '.join(variant['publish_text'].get('wording_warnings', []))
        elif op == "v2-edit":
            from v2_generation import review_v2, source_opening, check_company_ending, remap_edit_visuals
            ref = copy.deepcopy(ref)
            v2 = ref.get("v2") or {}
            variant = next((v for v in v2.get("variants", []) if v.get("id") == variant_id), None)
            if not variant:
                raise ValueError("请先选择一个 v2 变体")
            title_lines, lines, shots = (p.get(k, variant.get(k)) or [] for k in ("title_lines", "lines", "shots"))
            # A visual-only edit may retain the exact valid human decision.
            visual_only = (variant.get('status') == '已通过' and
                title_lines == variant.get('title_lines') and lines == variant.get('lines') and
                not any(k in p for k in ('angle_type', 'hook_type', 'object', 'hook_reason', 'uses_source_hook')) and
                production_voice(db, p.get('voice')) == production_voice(db, variant.get('voice')) and
                (p.get('focus') or (title_lines[0][:2] if title_lines else '')) == variant.get('focus'))
            saved_approval = copy.deepcopy(variant.get('approval')) if visual_only else None
            saved_quality = copy.deepcopy(variant.get('quality_review')) if visual_only else None
            if saved_approval:
                v2_batches.approved(db, {'ref_id':ref['id'], 'variant_id':variant_id,
                    'approval_id':saved_approval['id'], 'text_hash':saved_approval['text_hash']}, cfg)
            if len(title_lines) != 2 or any(not str(x).strip() for x in title_lines):
                raise ValueError("请填写两行标题")
            if v2.get("kind") == "fixed" and lines:
                raise ValueError("固定标题片型不填写正文")
            if v2.get("kind") == "fixed" and len(shots) != len(__import__("v2_generation").fixed_durations(ref)):
                raise ValueError("固定标题须按原片逐镜头填写画面建议")
            if v2.get('kind') == 'fixed' and (not shots or any(not str(x).strip() for x in shots)):
                raise ValueError('请填写画面建议')
            if v2.get('kind') != 'fixed' and not lines:
                raise ValueError('请填写正文')
            candidate = {**variant, "title_lines": title_lines, "lines": lines, "shots": shots}
            metadata = {key:str(p[key]).strip() for key in ("angle_type", "hook_type", "object", "hook_reason", "uses_source_hook") if key in p}
            if metadata:
                from v2_generation import validate_plans
                candidate.update(metadata, opening=lines[0] if lines else title_lines[0])
                validate_plans([candidate], [v for v in v2.get('variants', []) if v['id'] != variant_id])
            if candidate.get('stage'):
                v2_batches.check_group(ref, candidate)
            if v2.get('kind') != 'fixed' and (any(shots) or any(variant.get('shots') or []) or p.get('shot_files')):
                shots, shot_files = remap_edit_visuals(model, variant, lines, shots, p.get('shot_files'))
            elif v2.get('kind') != 'fixed':
                shots, shot_files = ['' for _ in lines], []
            else:
                shot_files = p.get('shot_files') if 'shot_files' in p else variant.get('shot_files', [])
            if lines != (variant.get('lines') or []) and variant.get('source_basis') in ('独立核对画面事实','已认可稿参考摘要'):
                variant.pop('source_basis', None)
            variant.update(metadata)
            variant.update(title_lines=title_lines, lines=lines, shots=shots, opening=lines[0] if lines else title_lines[0],
                           voice=production_voice(db, p.get("voice")), focus=p.get("focus") or title_lines[0][:2],
                           shot_files=shot_files or [])
            if not any(variant["focus"] in title for title in title_lines):
                raise ValueError("重点词须出现在标题中")
            from v2_generation import estimate, recent_voice_rate
            estimate(variant, v2.get("kind"), v2.get("duration", ref.get("duration", 0)), recent_voice_rate(db, variant["voice"]))
            if v2.get('style') == 'creative' and v2.get('kind') == 'subtitles':
                variant['duration'] = variant['estimated_seconds']
            variant.pop("last_render", None)
            variant.pop("approval", None)
            variant.pop("quality_review", None)
            variant["status"] = "待审批"
            if v2.get("kind") != "fixed":
                variant["source_hook"] = source_opening(v2.get("source_text", ""))
                if variant["estimated_seconds"] > float(v2.get("duration") or 60):
                    variant["length_note"] = "正文可能超过原片目标时长，请结合估时审阅；制作时将以所选音色实测为准。"
                else:
                    variant.pop("length_note", None)
            from writing_model import open_writer
            if visual_only:
                reviews = {variant['id']:variant['review']}
            else:
                writer = open_writer(cfg)
                try:
                    reviews = review_v2(writer, [variant], cfg)
                finally:
                    writer.close()
                from crossborder import warnings
                suggestions = [f'{quote}〔建议核对跨境用语：{terms}〕' for quote, terms in warnings([*title_lines, *lines])]
                if suggestions:
                    extra['message'] = '已保存人工文案。' + ' '.join(suggestions)
            if v2.get('source_verification'):
                review = reviews[variant['id']]
                if review.get('level') == 'pass': review['level'] = 'warn'
                ai = review.setdefault('ai', {'risk_level':'warn','issues':[]})
                if ai.get('risk_level') == 'pass': ai['risk_level'] = 'warn'
                ai.setdefault('issues', []).append({'quote':(variant.get('lines') or variant.get('title_lines') or [''])[0], 'reason':'参考来源尚待核对：' + str(v2['source_verification']), 'suggestion':'核对原片口播或画面字幕后重新复审'})
            check_company_ending(variant, v2.get("kind"), v2.get("source_text", ""), cfg, reviews[variant["id"]], ref, style=v2.get("style", "faithful"))
            variant["review"] = reviews[variant["id"]]
            if saved_approval:
                if saved_quality is not None:
                    variant['quality_review'] = saved_quality
                digest = v2_batches.check_review(ref, variant, cfg)
                if digest != saved_approval['text_hash'] or saved_approval['policy'] != policy_key(cfg) or saved_approval['stage'] != variant.get('stage'):
                    raise ValueError('画面编辑后审批指纹发生变化，请重新审批')
                variant['approval'] = saved_approval
                variant['status'] = '已通过'
            save_with_policy(db, ref, expected_policy, (lambda: pipeline.invalidate(db, ref['id'], variant_id)) if not saved_approval else None)
            pipeline.refresh(db, ref_id=ref['id'], variant_id=variant_id)
        elif op == "v2-render":
            variant = v2_batches.find_variant(ref, variant_id)
            spoken = ref['v2'].get('kind') == 'spoken'
            identity = 'single:' + variant['id'] + ':' + v2_batches.script_hash(variant)
            with (v2_batches.rotation_lock() if spoken else nullcontext()):
                voice = v2_batches.rotation_voice(db, identity) if spoken else None
                result = v2_batches.render_one(db, ref, variant, cfg, model=model, voice=voice, music_identity=identity, enforce_qc=True)
                variant["last_render"] = result
                def commit_local_render():
                    pipeline.require_not_abandoned(db,ref['id'],variant_id)
                    if spoken:
                        v2_batches.rotation_commit(db, identity, voice)
                try:
                    save_with_policy(db, ref, expected_policy, commit_local_render)
                except Exception:
                    output = Path(result["file"])
                    subtitle = Path(result['subtitle_file']) if result.get('subtitle_file') else None
                    if (subtitle is not None and subtitle.resolve() == output.with_suffix('.srt').resolve()
                            and subtitle.is_file() and result.get('subtitle_sha256')
                            and file_sha(subtitle) == result['subtitle_sha256']):
                        subtitle.unlink()
                    output.unlink(missing_ok=True)
                    raise
            extra.update(render_result=result, folder=str(Path(result["file"]).parent), message="成片已保存")
        else:
            raise ValueError("未知操作：" + op)
    return {**state(db, key), **extra}


def main():
    db = connect()
    model = Model()
    try:
        req = json.loads(sys.stdin.readline().lstrip("\ufeff"))
        result = dispatch(db, req, model)
        print(dump({"result": result}), flush=True)
    except Exception as error:
        print(dump({"error": str(error) or type(error).__name__}), flush=True)
        return 1
    finally:
        model.close()
        db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

