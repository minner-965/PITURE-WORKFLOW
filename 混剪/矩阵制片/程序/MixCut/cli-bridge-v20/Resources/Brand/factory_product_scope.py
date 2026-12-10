"""Current four-form factory product scope; preserve tablet-process evidence."""
from runtime_paths import path as runtime_path
import re
from pathlib import Path

MIN_SHOT_SECONDS = 1.0
NO_ACTION = '动作不足'
UNKNOWN_FORM = '剂型不明'
UNKNOWN_FOOD_USE = '食品用途未确认'
TEXT_CLEANUP_FAILED = '字处理不了'
EXCLUDED_PRODUCT = '出现拒收产品'
EXCLUDED_SCENE = '出现拒收场景'

# A single scene-level policy for intake and library use. Source titles are not
# proof that a particular machine is producing an allowed product.
EXCLUDED = ('软糖','凝胶糖果','糖浆','果冻','软性糖果','糖果浇注','熬糖','袋泡茶','茶包','代用茶','口服液','液体条装','液体灌装','液体饮料','液体饮品','果汁','饮料','饮品','宠物食品','宠物保健','宠粮','饲料','面包','面团','面片','黄油','肉类','咖啡粉','奶粉','零食','化妆品','护肤品','制药','药品','药物','医药生产','gummy','gummies','jelly','syrup','cosmetic','pharmaceutical')
UNCERTAIN = ('不确定','无法判断','不能判断','无法确认','不能确认','看不清','疑似','可能是','似乎','猜测','未确认')
EXCLUDED += ('配液罐','配液桶','液体配制','棕色小玻璃瓶灌装')
FORMS = {
    '片剂':('片剂','压片糖果','裸片','散片','压片'),
    '粉剂':('固体饮料','冲剂','粉剂','粉料','粉末','条包','条形小袋','条袋','袋装粉','罐装粉','粉包','混粉','蛋白粉','胶原蛋白肽粉','营养粉','益生菌粉'),
    '软胶囊':('软胶囊','压丸','胶皮'),
    '硬胶囊':('硬胶囊',),
}
STAGES = {
    '原料处理':('原料','投料','称量','混料','混合','搅拌','筛粉','筛选','配料'),
    '成型生产':('压片','成型','压丸','充填','填充','制粒','生产线','生产','加工','制作'),
    '包装':('包装','条包','封口','封袋','装袋','灌装','装瓶','旋盖','轧盖','扣盖','贴标','标签','贴标签','装盒','装箱','封箱','码盒','装罐'),
    '清洗消毒':('清洁','清洗','消毒','洗机','清场'),
    '设备操作':('设备操作','操作设备','操作机器','调试设备','操作机台','操作生产设备','设备运行','设备运转'),
    '质量检验':('质检','检验','检测','实验室','取样','化验','检重','称重','复核'),
    '成品展示':('成品展示',),
}
NON_FACTORY = ('广告','宣传海报','门店','商店','店铺','货架陈列','展示柜','直播带货','产品摆拍','口播','对着镜头讲话','对着镜头说话','三维动画','3d动画','电脑动画','ai生成','虚拟工厂','口罩生产','口罩制造','包装设计打样')
NON_FACTORY_ONLY = ('门店','商店','店铺','货架陈列','展示柜','直播带货','产品摆拍','口播','对着镜头讲话','对着镜头说话','三维动画','3d动画','电脑动画','ai生成','虚拟工厂','虚拟图像','分子模型','户外拍照','纯文字画面','办公室场景','人在办公室交谈')
FOOD_EVIDENCE = ('食品','保健','营养','膳食','食用','固体饮料','冲剂','粉包','蛋白粉','胶原蛋白肽粉','益生菌粉')
OWNED_SOURCE_ROOTS = {
    '工厂': Path(str(runtime_path('media_library') / '万物荟工厂')),
    '保税仓': Path(str(runtime_path('media_library') / '保税仓素材')),
}
WAREHOUSE_ACTIONS = ('搬运','装卸','卸货','叉车','码垛','托盘','输送','入库','出库','分拣','扫描','封箱','堆放','装车','卸车')


def owned_context(path):
    source = Path(path).resolve()
    for kind, root in OWNED_SOURCE_ROOTS.items():
        if source.is_relative_to(root.resolve()):
            return {'owned_kind':kind, 'owned_source':str(source)}
    return None


def _owned_kind(context):
    if not isinstance(context, dict) or not context.get('owned_source'):
        return None
    trusted = owned_context(context['owned_source'])
    return trusted['owned_kind'] if trusted == context else None

def _evidence_text(text):
    """Remove negated and on-screen enumerations, never turn them into evidence."""
    value = str(text or '')
    value = re.sub(r'(?:请判断|请问|问题是|判断)(?:[^。！？!?]*[？?])', '', value)
    value = re.sub(r'(?:标牌|宣传牌|宣传海报|广告牌|屏幕|字幕|文字|标签|标题|文案)(?:上|中|里)?[^。；;！？!?]*(?:写着|显示|列出|标有|写有|出现|是|为)[^。；;！？!?]*', '', value)
    value = re.sub(r'(?:并|还|同时)?列出了?[^。；;！？!?]*', '', value)
    products = '|'.join(sorted((re.escape(x) for x in set(EXCLUDED+NON_FACTORY+NON_FACTORY_ONLY).union(*(set(v) for v in FORMS.values()))), key=len, reverse=True))
    negated = (r'(?:不属于|不包含|不涉及|未见|并非|不是|无|排除|拒收|没有|未|并未|看不到|未能)'
               r'(?:看见|看到|观察到|发现|出现|呈现|显示|展示|识别出|辨认出|确认|使用|从事|涉及)?'
               r'(?:(?:的|任何|明显的|具体的|明确的|清楚的|正在使用的|正在进行的)[\s，,]*)*')
    value = re.sub(negated + r'(?:' + products + r')(?:[、或和及与，, ]+(?:' + products + r'))*',
                   '', value, flags=re.I)
    negated_clause = (r'(?:没有|未能|并未|未)(?:看到|看见|观察到|发现|出现|呈现|显示|展示|识别出|辨认出|确认)'
                      r'(?:(?!但是?|不过|然而|却|可以看到|能看到)[^，,。；;！？!?])*')
    value = re.sub(negated_clause, '', value)
    value = re.sub(r'(?:' + products + r')\s*(?:未见|未出现|未检出)(?=[。；，：,;:\s]|$)',
                   '', value, flags=re.I)
    value = re.sub(r'(?:可能(?:是|为)?|疑似|似乎|无法确定(?:是否)?|不能确定(?:是否)?|不确定(?:是否)?|无法判断(?:是否)?|是否)(?:的|为|是)?(?:' + products + r')(?:[、或和及与，, ]+(?:' + products + r'))*', '', value, flags=re.I)
    return value


def excluded_terms(text):
    value = _evidence_text(text).casefold().replace('固体饮料', '固体粉剂')
    # A generic equipment name alone does not establish the product being made.
    value = re.sub(r'(?:制药|药品|药物)(?:生产|加工|制造)?设备', '设备', value)
    found = [word for word in EXCLUDED if word.casefold() in value]
    filling = r'灌(?:装|注|入|进)|充填|填充'
    if (re.search(r'(?:棕色|褐色|琥珀色).{0,5}(?:小)?玻璃瓶', value)
            and re.search(filling, value) and not _forms(value)):
        found.append('棕色小玻璃瓶灌装')
    elif re.search(
        r'液体(?:正在|正|持续|依次|被|从[^，。]{1,6}){0,3}(?:被)?(?:' + filling + r')'
        r'|(?:瓶口|灌装头|灌装嘴|条包袋)[^，。；]{0,16}液体(?:正在|正)?(?:流入|滴入|注入|倒入)'
        r'|液体[^，。；]{0,16}(?:流入|滴入|注入|倒入)[^，。；]{0,8}(?:瓶|条包袋)',
        value,
    ):
        found.append('液体灌装')
    return list(dict.fromkeys(found))


def clearly_non_factory(answers):
    """Pre-screen only explicit non-production scenes after all three frames."""
    answers = [str(answer).strip() for answer in (answers or [])]
    if len(answers) != 3 or not all(answer.startswith('否') for answer in answers):
        return False
    observations = [answer for answer in answers if answer[1:].strip(' ，。；:：!！')]
    return bool(observations) and all(
        any(term in _evidence_text(answer).casefold() for term in NON_FACTORY_ONLY)
        for answer in observations
    )


def no_observed_motion(answers):
    """Explicit negative answers are only decisive if they describe no possible action."""
    answers = [str(answer).strip() for answer in (answers or [])]
    if len(answers) != 3 or not all(answer.startswith('否') for answer in answers):
        return False
    observations = [answer for answer in answers if answer[1:].strip(' ，。；:：!！')]
    explicit_absence = r'空镜|静止|没有任何动作|没有实际操作|完全没有生产|只(?:有|显示|展示|呈现)|仅(?:有|显示|展示|呈现)'
    uncertain = r'正在|运转|运行|动作是|输送|移动|流动|加工中|操作中|装入|拍打|遮挡|挡住|看不清|无法确定具体动作|(?:字幕|叠字|水印).{0,8}覆盖'
    return bool(observations) and all(re.search(explicit_absence, answer) and not re.search(uncertain, answer)
                                      for answer in observations)


def _forms(text):
    value = _evidence_text(text)
    return [name for name, words in FORMS.items() if any(w in value for w in words)]


def source_is_only_excluded(text):
    value = str(text or '')
    return bool(excluded_terms(value)) and not _forms(value)


def source_allows_cross_shot_context(title):
    """Mixed product sources require each shot to establish its own form."""
    return not bool(excluded_terms(title))


def source_context(title, source_url):
    """Title can corroborate one form only, with a traceable manufacturing source."""
    value = str(title or '')
    explicit = {'片剂':('片剂','压片糖果'), '粉剂':('粉剂','固体饮料','冲剂','粉包','蛋白粉','胶原蛋白肽粉','营养粉','益生菌粉'), '软胶囊':('软胶囊',), '硬胶囊':('硬胶囊',)}
    evidence = _evidence_text(value)
    forms = [name for name, words in explicit.items() if any(w in evidence for w in words)]
    if (re.search(r'宠物|宠粮|饲料|服装|服饰|辅料', value) or not re.match(r'^https?://[^/\s]+', str(source_url or ''), re.I)
            or not re.search(r'工厂|源头厂家|代工|生产线', value)
            or len(forms) != 1 or excluded_terms(value)):
        return None
    return {'verified':True, 'source_url':source_url, 'forms':forms,
            'evidence':{'source_title':value}}


def _trusted_forms(context):
    if not isinstance(context, dict) or context.get('verified') is not True: return []
    url = str(context.get('source_url') or '')
    if not re.match(r'^https?://[^/\s]+', url, re.I) or not context.get('evidence'): return []
    forms = context.get('forms') or context.get('form') or []
    if isinstance(forms, str): forms = [forms]
    forms = list(dict.fromkeys(form for form in forms if form in FORMS))
    return forms if len(forms) == 1 else []


def _uncertain_conclusion(text):
    # The model's answer is its initial conclusion; incidental uncertainty in
    # subsequent descriptive details does not invalidate a positive answer.
    answer = re.sub(r'^\s*(?:结论|回答)\s*[：:]\s*', '', str(text or ''))
    conclusion = re.split(r'[。；;，,：:！？!?]', answer, maxsplit=1)[0]
    return any(x in conclusion for x in UNCERTAIN)


def classify_scene(description, *, factory_context=None):
    """Classify visible evidence; optional context must itself be verified and traceable."""
    text = str(description or '').strip()
    evidence = _evidence_text(text)
    if not text: return {'eligible':False,'dosage_tags':[],'stage_tags':[],'reason':'缺少画面证据'}
    if excluded_terms(text): return {'eligible':False,'dosage_tags':[],'stage_tags':[],'reason':EXCLUDED_PRODUCT}
    if any(x.casefold() in evidence.casefold() for x in NON_FACTORY): return {'eligible':False,'dosage_tags':[],'stage_tags':[],'reason':EXCLUDED_SCENE}
    if _uncertain_conclusion(text): return {'eligible':False,'dosage_tags':[],'stage_tags':[],'reason':'画面证据不确定'}
    forms = _forms(text)
    stages = [name for name, words in STAGES.items() if any(w in evidence for w in words)]
    trusted = _trusted_forms(factory_context)
    own = _owned_kind(factory_context)
    if own == '保税仓':
        stages = ['保税仓'] if any(word in evidence for word in WAREHOUSE_ACTIONS) else []
    if forms and trusted and not set(forms).intersection(trusted):
        return {'eligible':False,'dosage_tags':forms,'stage_tags':stages,'process_tags':[],'reason':'画面剂型与已核工厂范围冲突'}
    if not forms: forms = trusted
    if not stages: return {'eligible':False,'dosage_tags':forms,'stage_tags':[],'reason':NO_ACTION}
    specific = []
    if any(w in text for w in ('条包','条袋','条形小袋')) and any(w in text for w in ('封口','封袋','封装')): specific.append('条包封口')
    if any(w in text for w in ('充填','填充')): specific.append('填充')
    for tag, words in (('旋盖',('旋盖','轧盖','扣盖')),('贴标',('贴标','标签')),('装盒',('装盒','装箱','封箱','码盒')),('清洗',('清洁','清洗','洗机')),('质检',('质检','检验','检测','化验'))):
        if any(w in text for w in words): specific.append(tag)
    if not (forms or own):
        reason = UNKNOWN_FORM
    elif not (trusted or own or any(w in evidence for w in FOOD_EVIDENCE)):
        reason = UNKNOWN_FOOD_USE
    else:
        reason = '符合工厂生产范围'
    return {'eligible':reason == '符合工厂生产范围','dosage_tags':forms,
            'stage_tags':list(dict.fromkeys(stages+specific)),
            'process_tags':[form+'／'+stage for form in forms for stage in specific], 'reason':reason}


# 2026-12-09: the 2B vision model answered a yes/no question with a bare 否 even while describing
# a worker in action, so intake rejected every shot. It now fills in fixed choices per frame
# (dense frames across the whole shot) and this code decides. Calibrated on 30 library shots and
# the 30 reviewed rejects; a hand holding an allowed form counts as usable once text is removed.
FRAME_QUESTION = """只看画面本身，逐项选择，严格按下面格式输出一行，不要解释：
类型=?｜动作=?｜形态=?｜液体=?｜描述=?
类型 只能选一个：生产车间实拍、实验室实拍、仓库实拍、家里或厨房、手拿产品展示或桌面摆拍、办公室会议室、门店展厅、户外、人对镜头讲话、动画插画或电脑图、海报或纯文字图表、其他
动作 只能选一个：投料倒料、称量、混合搅拌、过筛、制粒、压片、充填胶囊、压丸、封口封袋、装瓶、贴标、装盒装箱、清洗消毒、取样化验、按设备面板屏幕、手在机器上装料取料调试、机器自己在运转、设备静止没人动、人只看不动手、人站着走路或讲话、没有人也没有设备
形态 只能选一个：粉末、颗粒、片剂、硬胶囊、软胶囊、液体、看不出
液体 只能选一个：有配液罐或液体灌装、没有
描述 用一句话写看到的人、设备和正在做的事。
规则：
1. 卡通、插画、三维渲染、电脑合成画面一律选动画插画或电脑图。
2. 手拿着产品对镜头展示、桌上摆产品拍照，选手拿产品展示或桌面摆拍，即使背景像工厂。
3. 人只是站着、走路、讲话、摆姿势、看镜头，动作选人站着走路或讲话；人看着设备但手没碰，选人只看不动手。
4. 只有手正在碰物料、设备、样品，才选具体工序；不确定是哪道工序时，手碰机器选手在机器上装料取料调试，手点屏幕选按设备面板屏幕。
5. 洗手、冲洗用的水和实验室小试剂瓶不算配液罐或液体灌装。
6. 字幕、标题、水印和画面上的字都不看，不影响判断。"""
FRAME_KEYS = ('类型', '动作', '形态', '液体', '描述')
FRAME_SITES = ('生产车间', '实验室', '仓库实拍')
FRAME_DISPLAY = ('手拿产品', '桌面摆拍')
FRAME_NON_FACTORY = ('家里', '厨房', '办公室', '门店', '户外', '人对镜头', '动画', '海报', '纯文字')
FRAME_IDLE = ('站着走路或讲话', '没有人也没有设备')
FRAME_FORMS = {'粉末':'粉剂', '颗粒':'粉剂', '片剂':'片剂', '硬胶囊':'硬胶囊', '软胶囊':'软胶囊'}
FRAME_STAGES = (('原料处理', ('投料', '称量', '混合', '过筛')), ('成型生产', ('制粒', '压片', '充填', '压丸')),
                ('包装', ('封口', '装瓶', '贴标', '装盒')), ('清洗消毒', ('清洗',)), ('质量检验', ('取样',)),
                ('设备操作', ('面板', '机器', '设备静止', '只看')))


def parse_frame_answer(answer):
    """Read the fixed-choice line; None for free-text (legacy 是/否) answers."""
    text = ' '.join(str(answer or '').split())
    parts = re.split(r'[｜|]', text)
    if len(parts) < 2:
        return None
    fields = {}
    for i, part in enumerate(parts[:len(FRAME_KEYS)]):
        part = part.strip()
        m = re.match(r'^(类型|动作|形态|液体|描述)\s*[=:：]\s*(.*)$', part)
        if m: fields[m.group(1)] = m.group(2).strip()
        else: fields.setdefault(FRAME_KEYS[i], part)
    return fields if fields.get('类型') and fields.get('动作') else None


def frame_verdict(answer):
    """use / non_factory / liquid / idle for a fixed-choice answer; None for legacy answers."""
    d = parse_frame_answer(answer)
    if d is None: return None
    kind, act, form = d.get('类型', ''), d.get('动作', ''), d.get('形态', '')
    if any(x in kind for x in FRAME_NON_FACTORY): return 'non_factory'
    if d.get('液体', '').startswith('有') or form.startswith('液体') or excluded_terms(d.get('描述', '')): return 'liquid'
    if any(x in kind for x in FRAME_SITES) and act and not any(x in act for x in FRAME_IDLE): return 'use'
    if any(x in kind for x in FRAME_DISPLAY) and any(form.startswith(x) for x in FRAME_FORMS): return 'use'
    return 'idle'


def frame_supports_production(answer):
    """One frame of post-cleanup proof: a fixed-choice use frame, or a legacy answer starting 是."""
    verdict = frame_verdict(answer)
    return verdict == 'use' if verdict is not None else str(answer or '').strip().startswith('是')


def enough_production(answers):
    """Shot rule for dense frames: at least two usable frames and at least 40% of them."""
    count = sum(frame_supports_production(x) for x in answers)
    return count >= 2 and count >= .4 * len(answers)


def _classify_fixed_choice(answers, factory_context):
    n = len(answers)
    parsed = [parse_frame_answer(x) for x in answers]
    verdicts = [frame_verdict(x) for x in answers]
    production = [i for i, v in enumerate(verdicts) if v == 'use']
    non_factory = [i for i, v in enumerate(verdicts) if v == 'non_factory']
    rejected = [i for i, v in enumerate(verdicts) if v == 'liquid']
    observed = []
    for i in production:
        form = parsed[i].get('形态', '')
        observed += [v for k, v in FRAME_FORMS.items() if form.startswith(k)] + _forms(parsed[i].get('描述', ''))
    observed = list(dict.fromkeys(observed))
    trusted = _trusted_forms(factory_context)
    own = _owned_kind(factory_context)
    forms = observed or trusted
    if observed and trusted and not set(observed).intersection(trusted): forms = []
    stages = []
    for i in production:
        act, kind = parsed[i].get('动作', ''), parsed[i].get('类型', '')
        if any(x in kind for x in FRAME_DISPLAY): stages.append('成品展示'); continue
        stages += [name for name, words in FRAME_STAGES if any(w in act for w in words)]
    stages = list(dict.fromkeys(stages))
    if n < 3: reason = '三帧观察不完整'
    elif len(non_factory) * 3 >= n: reason = EXCLUDED_SCENE
    elif len(rejected) * 3 >= n: reason = EXCLUDED_PRODUCT
    elif not (len(production) >= 2 and len(production) >= .4 * n): reason = NO_ACTION
    elif not (forms or own): reason = UNKNOWN_FORM
    else: reason = '符合工厂生产范围'
    return {'eligible':reason == '符合工厂生产范围', 'dosage_tags':forms, 'stage_tags':stages, 'process_tags':[],
            'reason':reason, 'frames':[{'verdict':v, **(parsed[i] or {})} for i, v in enumerate(verdicts)],
            'production_count':len(production), 'production_frames':production, 'rejected_frames':rejected,
            'excluded_scene_frames':non_factory}


def _describes_visible_action(text, action_words):
    """Read affirmative clauses independently of the model's overall answer."""
    for clause in re.split(r'[，,。；;！？!?]', text):
        visible = _evidence_text(clause)
        if re.search(r'没有|未见|未在|未出现|并未|不是|并非|不在|无法确认|看不出|看不到|可能|似乎|疑似|不确定', visible):
            continue
        if not re.search(r'正在|正将|正把|持续|运转|运行|依次|正被|输送中', visible):
            continue
        if any(word in visible for word in action_words):
            return True
    return False


def classify_frames(answers, *, factory_context=None):
    """Judge three sampled frames independently, with a veto for visible exclusions."""
    answers = list(answers or [])
    # Fixed-choice shots: a frame the model answered off-format counts as a frame without action.
    if answers and sum(1 for x in answers if parse_frame_answer(x)) * 2 >= len(answers):
        return _classify_fixed_choice(answers, factory_context)
    frames = [classify_scene(x, factory_context=factory_context) for x in answers]
    rejected = [i for i, x in enumerate(answers) if excluded_terms(x)]
    non_factory = [i for i, answer in enumerate(answers)
                   if any(term in _evidence_text(answer).casefold() for term in NON_FACTORY_ONLY)]
    own = _owned_kind(factory_context)
    action_words = (WAREHOUSE_ACTIONS if own == '保税仓'
                    else tuple(word for words in STAGES.values() for word in words))
    production = []
    for i, answer in enumerate(answers):
        text = re.sub(r'^\s*(?:结论|回答)\s*[：:]\s*', '', str(answer or '')).strip()
        visible = _evidence_text(text)
        if any(term.casefold() in visible.casefold() for term in NON_FACTORY):
            continue
        visible_action = _describes_visible_action(text, action_words)
        confirmed = (text.startswith('是') and not _uncertain_conclusion(text)
                     and any(word in visible for word in action_words)
                     and not re.search(r'(?:与.{0,20}(?:生产|加工|制备|制造).{0,8}无关|(?:不是|并非|没有|未见|未在|不涉及).{0,12}(?:生产|加工|制备|制造|操作))', visible))
        if confirmed or visible_action:
            production.append(i)
    observed = list(dict.fromkeys(form for i in production for form in _forms(answers[i])))
    trusted = _trusted_forms(factory_context)
    forms = observed or trusted
    if observed and trusted and not set(observed).intersection(trusted): forms = []
    stages = list(dict.fromkeys(stage for i in production for stage in frames[i].get('stage_tags', [])))
    processes = list(dict.fromkeys(tag for i in production for tag in frames[i].get('process_tags', [])))
    food = bool(trusted or own or any(any(w in _evidence_text(a) for w in FOOD_EVIDENCE) for a in (answers[i] for i in production)))
    if rejected:
        reason = EXCLUDED_PRODUCT
    elif non_factory:
        reason = EXCLUDED_SCENE
    elif len(answers) != 3:
        reason = '三帧观察不完整'
    elif len(production) < 2:
        reason = NO_ACTION
    elif not (forms or own):
        reason = UNKNOWN_FORM
    elif not food:
        reason = UNKNOWN_FOOD_USE
    else:
        reason = '符合工厂生产范围'
    return {'eligible':reason == '符合工厂生产范围', 'dosage_tags':forms, 'stage_tags':stages, 'process_tags':processes,
            'reason':reason, 'frames':frames, 'production_count':len(production),
            'production_frames':production, 'rejected_frames':rejected,
            'excluded_scene_frames':non_factory}


def reviewed_labels(item):
    """Use the recorded scope labels of an independently reviewed source."""
    tags = item.get('legacy_classification') or item
    dosage = [value for value in tags.get('dosage_tags', ()) if value in FORMS]
    stages = [value for value in tags.get('stage_tags', ()) if value]
    pending = tags.get('status') == '待分类' and bool(tags.get('evidence'))
    return {'eligible':bool(item.get('reviewed') and ((dosage and stages) or pending)),
            'dosage_tags':dosage, 'stage_tags':stages, 'process_tags':tags.get('process_tags', []),
            'legacy_unclassified':pending}


def eligible(item):
    """Accept the current visual/cleanup proof or a recorded independent review."""
    if item.get('scope_status') in ('异业','食品用途待核','AI生成','非工厂场景','非四剂型','待逐镜核验'):
        return False
    auto = item.get('automatic_verification')
    if not auto:
        return reviewed_labels(item)['eligible']
    visual = auto.get('visual') or {}
    cleanup = auto.get('cleanup') or {}
    if not classify_frames(visual.get('answers', []), factory_context=item.get('factory_context'))['eligible']:
        return False
    if cleanup.get('output_sha256') != item.get('sha256'):
        return False
    try:
        from source_caption_guard import verify_auto_cleanup
        verify_auto_cleanup(item.get('file'), cleanup)
    except (OSError, ValueError, TypeError):
        return False
    return True


def classification_for_item(item):
    if not item.get('automatic_verification'):
        return {**reviewed_labels(item), 'eligible':eligible(item)}
    visual = item['automatic_verification'].get('visual') or {}
    result = classify_frames(visual.get('answers', []), factory_context=item.get('factory_context'))
    return {**result, 'eligible':eligible(item), 'legacy_unclassified':False}
