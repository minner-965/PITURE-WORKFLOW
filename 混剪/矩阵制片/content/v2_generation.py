"""基于环节话术生成完整口播；复审和镜头接口兼容原调用。"""
import re, uuid
from difflib import SequenceMatcher
from compliance import seconds, normalized, require_brand, review_many, local_check, stage_policy
from model import STRING, arr, obj, one, progress
from store import dump, policy_key
from stages import STAGES, classify_stage, skill_options, skill_stages, skill_text, stage_script, workspace_root, ending_issue, certificate_issue, company_quote, BONDED_ALTERNATIVE
from stage_quality import body_issues

def classify(ref):
    template = ref.get("template") or {}
    summary = str(template.get("summary", ""))
    rhythm = str(template.get("rhythm") or (ref.get("structure") or {}).get("rhythm", {}).get("subtitle_style", ""))
    if "逐镜校正" in summary and "未检出可确认的口播" in summary:
        if any(x in rhythm for x in ("叙述字幕", "字幕随工序", "字幕逐镜变化", "字幕逐句")):
            return "subtitles", "人工逐镜核实：无口播，画面字幕逐句叙述"
        if any(x in rhythm for x in ("未见叠加字幕", "固定白底信息栏", "固定标题", "始终显示", "持续显示")):
            return "fixed", "人工逐镜核实：无口播，只有固定标题或无叙述字幕"
        return "", "已核实无口播，但字幕是否叙述不明确，请核对画面后选片型"
    source = str(ref.get("transcript_source") or "")
    if ref.get("cues") and "Whisper" in source and "幻觉" not in source:
        return "spoken", "已有有效 Whisper 口播转写，请结合画面字幕核对"
    return "", "证据不足：请核对原片人声和画面字幕后手选片型"


def fixed_durations(ref):
    duration = float(ref.get("duration") or 0)
    cuts = ref.get("cuts") or []
    points = [0.0] + sorted(set(float(x) for x in cuts if 0 < float(x) < duration)) + [duration]
    return [b-a for a,b in zip(points, points[1:]) if b > a]


def relevant_brand(brand, source):
    """Offer only confirmed facts with direct wording in the source; omission is safe."""
    compact = normalized(source)
    grams = {compact[i:i+3] for i in range(max(0, len(compact)-2))}
    def related(fact):
        text = normalized(fact)
        return any(g in text for g in grams)
    return {"name": brand.get("name", ""),
            "selling_points": [x for x in brand.get("selling_points", []) if related(x)],
            "proof_points": [x for x in brand.get("proof_points", []) if related(x)]}


def source_opening(source):
    first = re.split(r"(?<=[。！？!?])|\n", source.strip(), maxsplit=1)[0].strip()
    return first


def generate_shots(model, lines, evidence=None):
    """Match each finished line to a concise, filmable subject and action."""
    if evidence:
        return [evidence if evidence in line else line for line in lines]
    def validate(candidate):
        shots = candidate['shots']
        # A string has a length and is iterable, but treating it as an array
        # silently turns a five-character answer into five one-character shots.
        if not isinstance(shots,list) or len(shots) != len(lines) or any(not isinstance(s,str) or len(re.sub(r'\s+','',s))<4 for s in shots):
            raise ValueError('必须为每句正文提供一条对应画面')
        objects=r'人|手|粉|胶囊|片剂|原料|瓶|桶|袋|盒|货|产品|样品|设备|机器|仪器|料斗|传送|输送|纸|单据|台面|电脑|仓库'
        actions=r'拿|持|看|查|核对|读取|阅读|展示|指向|操作|混合|搅拌|混料|称量|称重|投料|灌装|填充|压片|出料|转动|运行|搬运|移动|排列|挑选|取样|检验|检测|封口|打开|交接|记录|装入'
        if any(not re.search(objects,s) or not re.search(actions,s) for s in shots):
            raise ValueError('每条画面须包含可见的主体动作')
        if any('需补拍' in s or re.search(r'FDA\s*认证', s, re.I) for s in shots):
            raise ValueError('尚未查库，请描述画面，不要预先标记需补拍或写 FDA 认证')
        if any(re.search(r'证书|证件|标识|标志|文件|报表', shot) and not re.search(r'证书|证件|标识|标志|文件|报表|来源证', line) for line, shot in zip(lines, shots)):
            raise ValueError('画面不得虚构正文未提及的证书、文件或标识')
    return model.ask('仅为以下已定稿逐句提供可拍的物体和动作，每句尽量一个主体和一个动作，按成稿顺序一一对应，不改写正文；尚未查库，不判断是否需补拍。不要设计文字、证书、报表、文件或未确认的实物，不要把设施注册说成产品注册：\n' + dump(lines), obj(shots=arr(STRING)), validate)['shots']


def remap_edit_visuals(model, variant, lines, shots, shot_files=None):
    """Keep visual bindings with identical lines; only regenerate stale descriptions."""
    old_lines = variant.get('lines') or []
    old_shots = variant.get('shots') or []
    old_files = variant.get('shot_files') or []
    supplied_shots = shots or []
    supplied_files = shot_files if isinstance(shot_files, list) else None
    clear_all_files = supplied_files == [] and bool(old_files)
    used, result_shots, result_files, missing = set(), [], [], []
    for i, line in enumerate(lines):
        match = next((j for j, old in enumerate(old_lines) if j not in used and old == line), None)
        if match is not None: used.add(match)
        incoming = supplied_shots[i] if i < len(supplied_shots) else ''
        old_at_index = old_shots[i] if i < len(old_shots) else None
        explicit_shot = bool(incoming and incoming != old_at_index and (match is None or incoming != (old_shots[match] if match < len(old_shots) else None)))
        if explicit_shot:
            result_shots.append(incoming)
        elif match is not None and match < len(old_shots):
            result_shots.append(old_shots[match])
        else:
            result_shots.append('')
            missing.append(i)
        incoming_file = supplied_files[i] if supplied_files is not None and i < len(supplied_files) else None
        old_file_at_index = old_files[i] if i < len(old_files) else None
        explicit_file = supplied_files is not None and i < len(supplied_files) and incoming_file != old_file_at_index and (match is None or incoming_file != (old_files[match] if match < len(old_files) else None))
        if clear_all_files:
            result_files.append({})
        elif explicit_file:
            result_files.append(incoming_file or {})
        elif match is not None and not explicit_shot and match < len(old_files):
            result_files.append(old_files[match])
        else:
            result_files.append({})
    if missing:
        generated = generate_shots(model, [lines[i] for i in missing])
        for i, shot in zip(missing, generated): result_shots[i] = shot
    return result_shots, result_files


def attribution_source(source, ref, style):
    from stages import evidence
    return evidence(ref, source)

def company_ending_issue(variant, kind, source, cfg, ref=None, style='faithful'):
    if not cfg.get('enabled') or not any(x in (cfg.get('brand') or {}).get('name', '') for x in ('万物荟', '萬物薈')): return ''
    stage = variant.get('stage') or ((ref or {}).get('v2') or {}).get('stage')
    if not stage: return '缺少环节，请重新生成或手动选择环节'
    return ending_issue(stage, ''.join(variant.get('lines') or []))

def check_company_ending(variant, kind, source, cfg, review, ref=None, style='faithful'):
    issue = company_ending_issue(variant, kind, source, cfg, ref, style)
    if issue:
        if review['level'] == 'pass': review['level'] = 'warn'
        if review['ai']['risk_level'] == 'pass': review['ai']['risk_level'] = 'warn'
        review['ai']['issues'].append({'quote': ''.join((variant.get('lines') or [])[-2:]), 'reason':'环节服务需核对', 'suggestion':issue})

def validate_plans(plans, siblings=(), rewrite_variant=None, policy=None):
    policy = skill_text() if policy is None else policy
    angles = skill_options(policy, '切入角度')
    hooks = skill_options(policy, '钩子类型')
    all_items = list(siblings) + list(plans)
    for item in plans:
        if item.get('angle_type') not in angles or item.get('hook_type') not in hooks: raise ValueError('角度或钩子类型不在允许列表')
        if not all(str(item.get(k, '')).strip() for k in ('object','opening','hook_reason')): raise ValueError('计划须写具体对象、开头及理由')
        if normalized(item['object']) in ('政策','风险','差异','成分','产品','证书','规则','客户','老板','政策风险','入仓风险','产品风险'): raise ValueError('对象不可只写抽象风险、政策或差异，要写具体产品、证书或老板处境')
        if item.get('uses_source_hook') not in ('yes','no'): raise ValueError('须说明是否沿用原钩子')
    for field in ('angle_type', 'hook_type', 'object'):
        values = [normalized(str(p.get(field, ''))) for p in all_items if p.get(field)]
        if len(values) != len(set(values)): raise ValueError(field + ' 不能重复')
    if sum(p.get('uses_source_hook') == 'yes' for p in all_items) > 1: raise ValueError('最多一篇沿用原钩子')
    for i, item in enumerate(all_items):
        opening = normalized(str(item.get('opening') or ((item.get('lines') or [''])[0])))
        for other in all_items[:i]:
            previous = normalized(str(other.get('opening') or ((other.get('lines') or [''])[0])))
            if opening and previous and SequenceMatcher(None, opening, previous).ratio() > .7: raise ValueError('开头过于相似')

_REVIEW_NOISE = re.compile(r"[\s　，。、；：！？,.;:!?“”\"'‘’「」『』《》〈〉（）()【】\[\]…—\-·/]+")

def _review_norm(text):
    return _REVIEW_NOISE.sub('', text or '')

def screen_review_issues(issues, texts, rule_text):
    """Keep reviewer issues that quote a real draft sentence and a real rule.

    Quotes and rules are compared without spaces and punctuation; an issue keyed to the
    whole group or to the wrong draft moves to the draft its quote comes from. Issues that
    still cannot be verified are dropped instead of failing the whole group."""
    kept, dropped = [], []
    norm_texts = {key: _review_norm(text) for key, text in texts.items()}
    norm_rules = _review_norm(rule_text)
    for issue in issues:
        if not isinstance(issue, dict):
            dropped.append({'issue': issue, 'why': '格式不对'}); continue
        quote = _review_norm(issue.get('quote') if isinstance(issue.get('quote'), str) else '')
        rule = _review_norm(issue.get('rule') if isinstance(issue.get('rule'), str) else '')
        if not str(issue.get('reason', '')).strip() or not str(issue.get('suggestion', '')).strip():
            dropped.append({'issue': issue, 'why': '缺理由或建议'}); continue
        key = issue.get('draft')
        if not quote or not (key in norm_texts and quote in norm_texts[key]):
            owners = [k for k, t in norm_texts.items() if quote and quote in t]
            if len(owners) != 1:
                dropped.append({'issue': issue, 'why': '引用对不上本组原句'}); continue
            key = owners[0]
        if not rule or rule not in norm_rules:
            dropped.append({'issue': issue, 'why': '规则对不上现行 skill 或授权话术'}); continue
        kept.append({**issue, 'draft': key})
    return kept, dropped


def generate(ref, cfg, model, kind='auto', source='', count=3, supplied_titles=None, previous=None, style='faithful', voice_rate=None, safe_source=False, source_verified=False, source_origin='', stage_override=None, rewrite_variant=None, feedback=None):
    require_brand(cfg)
    stage_cfg = stage_policy(cfg)
    if kind in (None, '', 'auto'): kind, _ = classify(ref)
    if kind not in ('fixed','spoken','subtitles'): raise ValueError('请选择原片类型')
    if not 1 <= count <= 5 or (rewrite_variant and count != 1): raise ValueError('篇数无效')
    source_kind = kind
    if kind == 'fixed': kind = 'spoken'
    source = str(source or '').strip() or '\n'.join(str(c.get('text','')) for c in ref.get('cues',[]) if c.get('text'))
    if not source and not (ref.get('verified_screen_facts') or {}).get('facts'): raise ValueError('请先提取并核对原片文字')
    policy = skill_text(); names = skill_stages(policy)
    if stage_override is not None and stage_override not in names: raise ValueError('未知环节')
    siblings = list((previous or {}).get('variants') or [])
    if len(siblings) + count > 5: raise ValueError('同组最多5篇')
    duration = float(ref.get('duration') or 0); target = min(duration,60) if duration > 0 else 40
    lower = 135 if duration > 60 or duration <= 0 else max(30,round(target*4.5*.85))
    upper = min(270,round(target*4.5*1.08)) if duration > 0 else 225
    lower = min(lower, upper)
    examples = (workspace_root() / '万物荟/WWHP/run/文案修订/环节版示范五篇_20261201.md').read_text('utf-8-sig')
    stages = [stage_override] if stage_override and stage_override != 'none' else [k for k in names if k != 'none']
    allowed = {k:stage_script(k) for k in stages}
    angles = skill_options(policy,'切入角度'); hooks = skill_options(policy,'钩子类型')
    slots = [f'draft{i}' for i in range(1,count+1)]
    fields = obj(angle_type=one(angles),hook_type=one(hooks),object=STRING,opening=STRING,uses_source_hook=one(('yes','no')),hook_reason=STRING,title_top=STRING,title_bottom=STRING,lines=arr(STRING))
    schema = obj(stage=one(names),reason=STRING,drafts=obj(**{key:fields for key in slots}))
    context = ('【文案技能全文】\n'+policy+'\n【五篇示范】\n'+examples+'\n【素材原文】\n'+source+'\n【各环节授权话术】\n'+dump(allowed)+'\n【已有兄弟稿】\n'+dump(siblings)+'\n环节选项：'+dump(names)+'；reason 根据素材原文说明为何选这个环节，勿写另一个切入角度。每篇返回完整口播。目标字数 '+str(lower)+'–'+str(upper)+'。')
    if stage_override is not None: context += '\n指定环节：'+stage_override
    if rewrite_variant: context += '\n重写目标：'+dump(rewrite_variant)
    if feedback:
        context += '\n【本次飞书退回的审核意见】\n'+str(feedback)+'\n按照意见针对性重写，原素材和已授权事实不变，继续遵循上述正式文案 skill。'
    def structural(result):
        stage=result['stage']; reason=result['reason']
        if stage not in names or not isinstance(reason,str) or not reason.strip(): raise ValueError('须给出对应环节和理由')
        if stage_override is not None and stage!=stage_override: raise ValueError('生成环节与指定环节不一致')
        if stage=='none': return stage,reason,[]
        rows=[result['drafts'][slot] for slot in slots]
        for row in rows:
            lines=row['lines']; titles=[row['title_top'],row['title_bottom']]
            if not isinstance(lines,list) or not lines or not all(isinstance(x,str) and x.strip() for x in lines) or not all(isinstance(x,str) and x.strip() for x in titles): raise ValueError('标题与完整正文不能为空')
            row['opening'] = lines[0]
        validate_plans(rows,siblings,rewrite_variant,policy)
        return stage,reason,rows
    progress('正在一次生成整组口播')
    raw=model.ask(context+'\n一次返回整组；不能对应时 stage=none 并给理由。',schema)
    stage,reason,rows=structural(raw)
    if stage=='none':
        return {'kind':kind,'source_kind':source_kind,'style':style,'source_text':source,'evidence':classify(ref)[1],'stage':'none','stage_reason':reason,'variants':[],'creative_plans':[]}
    def titles_for_check(row):
        return [row['title_top'], row['title_bottom']]
    from crossborder import warnings as crossborder_warnings, skill_rule as crossborder_rule
    context += '\n【跨境用语必检】\n' + crossborder_rule()
    def deterministic(items):
        errors=[]
        for i,row in enumerate(items):
            text='\n'.join([row['title_top'],row['title_bottom'],*row['lines']]);size=len(normalized(''.join(row['lines'])))
            if not lower <= size <= upper: errors.append(f'第{i+1}篇字数 {size} 不在 {lower}–{upper}')
            for sentence, terms in crossborder_warnings([*titles_for_check(row), *row['lines']]):
                errors.append(f'第{i+1}篇跨境用语漏项：{sentence}（{terms}）')
            for hit in local_check(text,stage_cfg['rules'],stage_cfg):
                if hit['level']=='block': errors.append(f"第{i+1}篇禁用词：{hit['quote']}")
            if stage=='certificate':
                issue=certificate_issue(text,''.join(row['lines']),None)
                if issue: errors.append(f'第{i+1}篇：{issue}')
        return errors
    review_schema=obj(issues=arr(obj(draft=STRING,quote=STRING,rule=STRING,reason=STRING,suggestion=STRING)))
    review_prompt=(context+'\n【待审稿】\n'+dump(raw)+'\n独立复审：对照原文和对应授权话术，逐项检查事实归属、跨境用语、正文空话、标题、三篇区别和收尾。结合前后文看收尾是否接回开头、说明客户交什么及万物荟做什么、避免正文的具体损失，不要求重复前一句。上不了架是风险，避开误区是建议，不能只因这些措辞当作保证。只报真问题，quote 摘录该稿原句，rule 逐字摘录现行 skill 或对应授权话术中的规则，说明原因及建议。无问题返回空 issues。')
    progress('正在独立复审整组口播')
    audited=model.ask(review_prompt,review_schema)
    issues=audited.get('issues')
    if not isinstance(issues,list): raise ValueError('复审结果缺少问题列表')
    texts={key:'\n'.join([raw['drafts'][key]['title_top'],raw['drafts'][key]['title_bottom'],*raw['drafts'][key]['lines']]) for key in slots}
    issues,dropped=screen_review_issues(issues,texts,policy+'\n'+allowed.get(stage,''))
    if dropped: progress(f'复审有 {len(dropped)} 条问题对不上原句或原规则，已舍弃')
    errors=deterministic(rows)
    if issues or errors:
        progress('正在按具体问题修改一次')
        original_stage = stage
        raw=model.ask(context+'\n【原稿】\n'+dump(raw)+'\n【复审问题】\n'+dump(issues)+'\n【本地检查】\n'+dump(errors)+'\n仅修正上述真实问题，返回完整整组；没有问题的文字保持原样。',schema)
        stage,reason,rows=structural(raw)
        if stage != original_stage: raise ValueError('修改后不能更改已选环节')
        errors=deterministic(rows)
    if any('禁用词' in error or '跨境用语漏项' in error for error in errors):
        raise ValueError('修改后仍有必须修正的问题：' + '；'.join(errors))
    variants=[]
    for i,row in enumerate(rows):
        lines=list(row['lines']); plan={k:row[k] for k in ('angle_type','hook_type','object','opening','uses_source_hook','hook_reason')}
        v={**plan,'id':uuid.uuid4().hex,'stage':stage,'stage_reason':reason,'title_lines':[row['title_top'],row['title_bottom']],'lines':lines,'shots':['' for _ in lines],'source_hook':source_opening(source),'status':'待审批','estimated_seconds':round(len(normalized(''.join(lines)))/4.5,2),'estimate_basis':'按每秒4.5字估算，实际以配音为准','shot_note':'画面尚未匹配，出片前须补充并复核'}
        warnings=[{'quote':'','reason':e,'suggestion':'人工核对后修改'} for e in errors if e.startswith(f'第{i+1}篇')]
        v['review']={'level':'warn' if warnings else 'pass','local':[],'ai':{'risk_level':'warn' if warnings else 'pass','issues':warnings},'policy':policy_key(cfg)}
        if before_revision := [issue for issue in issues if issue['draft']==slots[i]]:
            v['review']['before_revision_issues'] = before_revision
        variants.append(v)
    return {'kind':kind,'source_kind':source_kind,'style':style,'source_text':source,'evidence':classify(ref)[1],'stage':stage,'stage_reason':reason,'variants':variants,'creative_plans':[{k:r[k] for k in ('angle_type','hook_type','object','opening','uses_source_hook','hook_reason')} for r in rows],'generation_method':'整组生成、独立复审及至多一轮修改'}

def estimate(variant, kind, duration, rate=None):
    if kind == "fixed":
        variant.update(estimated_seconds=round(float(duration), 2), estimate_basis="原片实际时长")
    else:
        count = len(normalized("".join(variant.get("lines") or [])))
        variant["estimated_seconds"] = round(count / (rate or 4.5), 2)
        variant["estimate_basis"] = (f"按同音色最近成片 {rate:.2f} 字/秒估算" if rate else "无同音色实测记录，暂按每秒 4.5 字估算；以实际配音为准")


def recent_voice_rate(db, voice):
    import json
    from render import require_current_voice
    candidates = []
    for row in db.execute("SELECT data FROM refs"):
        try:
            data = json.loads(row[0])
            for variant in (data.get("v2") or {}).get("variants") or []:
                r = variant.get("last_render") or {}
                if r.get("voice") == voice and r.get("speech_chars", 0) and r.get("speech_seconds", 0):
                    try:
                        require_current_voice(r)
                    except (OSError, ValueError, KeyError, TypeError):
                        continue
                    candidates.append(r)
        except (TypeError, ValueError, KeyError):
            continue
    if not candidates:
        return None
    latest = max(candidates, key=lambda r: r.get("rendered_at", ""))
    return latest["speech_chars"] / latest["speech_seconds"]


def review_v2(model, variants, cfg, historical=False):
    """Review against the live skill and stage-specific authorization without rewriting."""
    import hashlib
    policy=skill_text()
    examples=(workspace_root()/'万物荟/WWHP/run/文案修订/环节版示范五篇_20261201.md').read_text('utf-8-sig')
    results={}
    for start in range(0,len(variants),5):
        batch=variants[start:start+5]
        authorized={v['id']:stage_script(v['stage']) if v.get('stage') in STAGES and v.get('stage')!='none' else '' for v in batch}
        texts={v['id']:review_text(v) for v in batch}
        issue_schema=obj(quote=STRING,rule=STRING,reason=STRING,suggestion=STRING)
        schema=obj(**{key:obj(risk_level=one(['pass','warn','block']),issues=arr(issue_schema)) for key in texts})
        mode=('历史稿模式：只指出有明确依据的事实、未经授权公司能力或真实收尾问题；不因后来新增的跨境命名、用词或选题格式要求回判历史稿。' if historical else '新稿模式：按现行规则审查跨境表述、事实、环节、正文和收尾。')
        prompt=('你是中文工厂口播复核员。只报告有证据的真实问题，不要猜测。'+mode+
          '逐稿依据完整技能规则、该稿对应的授权环节话术及品牌资料。上不了架是可能风险，不是保证能上架；避开误区是建议，不是保证效果。'
          '整体结合全文及相邻句理解，不得把已说明的对象、配方、目标仓、客户交付或损失误说成没说；不要求结尾机械重复前文。前文建议老板问仓、结尾工厂说会给入仓建议，可以自然承接，缺一句过渡或未重复交付动作不算真实问题；全文没有声称具体损失时，不得编出损失要求补写。用户确认的五篇示范是收尾尺度的依据，不因同类表达与示范一样简洁而判错。'
          '逐条引用该稿实际原句 quote，rule 必须逐字摘录本技能或该稿授权话术中的相关规则，说明为什么原句违反该规则及如何修改。'
          '对收尾检查三件事：接回开头的具体对象、客户交给工厂什么与工厂做什么、避免正文所说的具体损失。全文若只列企业拥有能力、跟踪或数据，却未说明客户交什么及企业如何用于解决客户问题，必须报告；不得要求重复前文已经交代的内容。历史稿不因后来增加的跨境命名漏字而报错。'
          '没有真实问题时返回 pass 和空 issues；warn/block 必须有问题。不要仅因风险描述或合理规避措辞报警。'
          '\n【现行完整技能】\n'+policy+'\n【用户确认的五篇示范，作为连贯性尺度】\n'+examples+'\n【逐稿授权环节话术】\n'+dump(authorized)+'\n【品牌资料】\n'+dump(cfg.get('brand',{}))+'\n【待复核原文】\n'+dump(texts))
        answers=model.ask(prompt,schema)
        for variant in batch:
            key=variant['id'];text=texts[key];entry=answers.get(key)
            if not isinstance(entry,dict) or entry.get('risk_level') not in ('pass','warn','block') or not isinstance(entry.get('issues'),list):
                raise ValueError('复核结果结构不完整：'+str(key))
            if (entry['risk_level']=='pass') != (not entry['issues']):raise ValueError('复核等级和问题列表不一致：'+str(key))
            issues=[]
            for problem in entry['issues']:
                quote=problem.get('quote');rule=problem.get('rule');reason=problem.get('reason');suggestion=problem.get('suggestion')
                if not isinstance(quote,str) or not quote.strip() or quote not in text:raise ValueError('复核问题必须引用本稿原句：'+str(key))
                if not isinstance(rule,str) or not rule.strip() or rule not in (policy+'\n'+authorized[key]):raise ValueError('复核问题必须引用真实规则：'+str(key))
                if not isinstance(reason,str) or not reason.strip() or not isinstance(suggestion,str) or not suggestion.strip():raise ValueError('复核问题缺少原因或建议：'+str(key))
                issues.append(dict(quote=quote,rule=rule,reason=reason,suggestion=suggestion))
            local=[] if historical else [hit for hit in local_check(text, stage_policy(cfg)['rules'], cfg) if hit['level']=='block']
            # Read the user-confirmed counterexample from the current skill, not a copied phrase.
            example=re.search(r'结尾只说“([^”]+)”',policy)
            spoken=''.join(variant.get('lines') or [])
            sentences=[part.strip() for part in re.split(r'[。！？!?；;]+',spoken) if part.strip()]
            if example and sentences and normalized(sentences[-1])==normalized(example.group(1)):
                quote=sentences[-1]
                local.append(dict(level='warn',quote=quote,rule=example.group(0),category='收尾未接客户问题',position=text.rfind(quote),
                    reason='技能明确指出只报告企业能力、未说明与客户问题的关系不算完整收尾',
                    suggestion='结合全文说明客户需要提供什么，以及工厂如何帮助解决本篇问题'))
            for match in re.finditer(r'FDA\s*认证',text,re.IGNORECASE):
                local.append(dict(level='block',quote=match.group(),category='FDA 表述',position=match.start(),reason='只能按资料说 FDA 注册',suggestion='核实后改为 FDA 注册'))
            level='block' if any(hit['level']=='block' for hit in local) else ('warn' if local and entry['risk_level']=='pass' else entry['risk_level'])
            results[key]=dict(level=level,local=local,ai=dict(risk_level=entry['risk_level'],issues=issues),policy=policy_key(cfg),text_hash=hashlib.sha256(text.encode('utf8')).hexdigest())
    return results


def review_text(variant):
    return "\n".join((variant.get('title_lines') or []) + (variant.get('lines') or []) + (variant.get('shots') or []))

def source_service_warnings(source, variant, brand, authorized=''):
    """Detect enumerated competitor services attributed to our brand without evidence."""
    evidence = normalized(dump({k: brand.get(k, []) for k in ('selling_points','proof_points')}) + authorized)
    services = set()
    for sentence in re.split(r'[。！？!?；;\n]', source):
        match = re.search(r'(?:我们|本厂|我厂|我司|本公司)[^，。！？；;]{0,25}?(?:提供|涵盖|包含|承接)([^。！？；;]+)', sentence)
        if not match or not re.search(r'[、，,]', match.group(1)): continue
        for item in re.split(r'[、，,]', match.group(1)):
            item = re.sub(r'^(?:为您|给您|包括|有|可提供|提供|以及|和|及)', '', item.strip())
            item = re.sub(r'(?:等.*|等)$', '', item).strip()
            if 2 <= len(item) <= 12 and normalized(item) not in evidence: services.add(item)
    warnings=[]
    for sentence in re.split(r'(?<=[。！？!?；;])|\n', '\n'.join((variant.get('title_lines') or [])+(variant.get('lines') or []))):
        if not re.search(r'(?:我们|我厂|本厂|我司|本公司|万物荟)[^。！？!?；;]{0,30}(?:提供|能|可|负责|帮|承接|支持|安排|做)', sentence): continue
        if re.search(r'(?:能否|是否|可否|有没有|是否能|能不能|可以吗|如何|怎么|怎样|请问)', sentence): continue
        for item in sorted(services):
            if normalized(item) in normalized(sentence):
                warnings.append({'quote':sentence.strip(),'reason':f'原片提到「{item}」，我方资料及本环节话术未找到对应项目','suggestion':'核实我方服务依据；无依据则删除或改为买家核对问题'})
    return warnings

def audit_attribution(model, variants, source, cfg, reviews, style='faithful'):
    rows = {f'v{i+1}': [*(v.get('title_lines') or []), *(v.get('lines') or [])] for i,v in enumerate(variants)}
    schema = obj(**{k:obj(issues=arr(obj(line=one([str(i+1) for i in range(len(lines))]), reason=STRING, suggestion=STRING))) for k,lines in rows.items()})
    context={f'v{i+1}':stage_script(v['stage']) if v.get('stage') in STAGES and v.get('stage') != 'none' else '' for i,v in enumerate(variants)}
    for i,v in enumerate(variants):
        r=reviews[v['id']]
        warnings=source_service_warnings(source,v,cfg['brand'],context[f'v{i+1}'])
        if warnings:
            if r['level']=='pass': r['level']='warn'
            if r['ai']['risk_level']=='pass': r['ai']['risk_level']='warn'
            r['ai']['issues'].extend(warnings)
    prompt=('独立核对文案事实和品牌服务，只可依据对应环节授权话术；参考方资料不可归我方。检查虚构事实、成分通关断言、证书用途、绝对承诺和超范围剂型；无问题返回空 issues。引用行号并说明理由和修改建议。\n素材：'+source+'\n品牌资料：'+dump({k:v for k,v in cfg['brand'].items() if k != 'call_to_action'})+'\n各稿授权话术：'+dump(context)+'\n按行编号的文案：'+dump({k:{str(i+1):x for i,x in enumerate(lines)} for k,lines in rows.items()}))
    def validate(value):
        for k,lines in rows.items():
            for issue in value[k]['issues']:
                if issue['line'] not in [str(i+1) for i in range(len(lines))] or not issue['reason'].strip() or not issue['suggestion'].strip(): raise ValueError('须引用有效行号并说明理由和建议')
    try: result=model.ask(prompt,schema,validate)
    except (ValueError,RuntimeError):
        for v in variants:
            r=reviews[v['id']]
            if r['level']=='pass': r['level']='warn'
            if r['ai']['risk_level']=='pass': r['ai']['risk_level']='warn'
            r['ai']['issues'].append({'quote':(v.get('lines') or [''])[0], 'reason':'事实与归属复审未完成', 'suggestion':'核对授权话术并重新复审'})
        return
    for i,v in enumerate(variants):
        key=f'v{i+1}'; r=reviews[v['id']]
        for issue in result[key]['issues']:
            if r['level']=='pass': r['level']='warn'
            if r['ai']['risk_level']=='pass': r['ai']['risk_level']='warn'
            r['ai']['issues'].append({'quote':rows[key][int(issue['line'])-1], 'reason':issue['reason'], 'suggestion':issue['suggestion']})
