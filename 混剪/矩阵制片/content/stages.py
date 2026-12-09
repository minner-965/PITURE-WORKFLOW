"""跨境环节分类、授权话术和服务检查。"""
import re
from model import obj, one, STRING
from store import ROOT, dump
import os
from pathlib import Path

def workspace_root():
    return Path(os.environ.get("MIXCUT_MATRIX_WORKSPACE", ROOT)).expanduser().resolve()

def skill_text():
    return (workspace_root() / ".agents/skills/rewrite-wanwuhui-videos/SKILL.md").read_text("utf-8-sig")

def skill_options(source, header, count=None):
    lines = source.splitlines()
    try:
        index = next(i for i, line in enumerate(lines) if line.startswith("| " + header + " |"))
    except StopIteration as error:
        raise ValueError("文案 skill 缺少表格：" + header) from error
    values = []
    for line in lines[index + 2:]:
        if not line.startswith("|"): break
        values.append(line.split("|")[1].strip())
    if not values or len(values) != len(set(values)) or (count is not None and len(values) != count):
        raise ValueError("文案 skill 表格的选项不完整或重复：" + header)
    return tuple(values)

def skill_stages(source):
    names = skill_options(source, "环节", len(STAGES) - 1)
    return {**dict(zip((key for key in STAGES if key != "none"), (name.removesuffix("（类型）") for name in names))), "none": "不适用"}

STAGES = {"label":"跨境标签违规", "ingredient":"跨境成分违规", "content":"成分含量不虚标", "certificate":"证书办理", "bonded":"入保税仓", "ecommerce":"跨境电商选品与平台规则", "none":"不适用"}
KEYWORDS = {"label":("标签", "瓶贴", "宣传语"), "ingredient":("成分", "原料", "配方", "胶囊", "片剂", "粉剂"), "content":("含量", "虚标", "检测报告"), "certificate":("证书", "证件", "资质", "证明"), "bonded":("保税仓", "入仓", "进仓"), "ecommerce":("选品", "平台规则", "上架", "电商运营", "消费者喜好")}

def evidence(ref, source):
    parts = [str(source or '')]
    # Only editor-confirmed visuals may be used as fact; names and paths are excluded.
    if ref.get('status') == '已校正模板':
        template = ref.get('template') or {}
        parts.extend(str(template.get(k) or '') for k in ('summary', 'hook', 'ending'))
        for unit in template.get('units') or []:
            if isinstance(unit, dict): parts.extend(str(unit.get(k) or '') for k in ('text', 'visual', 'description'))
    facts = (ref.get('verified_screen_facts') or {}).get('facts') or []
    parts.extend(str(x.get('text') or '') if isinstance(x, dict) else str(x) for x in facts)
    return '\n'.join(x for x in parts if x.strip())

def classify_stage(ref, source, model=None, policy=None):
    text = evidence(ref, source)
    if not text.strip(): raise ValueError('缺少原文或已校正画面，无法判断环节')
    if model is not None:
        policy = policy if policy is not None else skill_text()
        options = skill_stages(policy)
        schema = obj(stage=one(options), reason=STRING)
        def validate(value):
            if value['stage'] not in options or not value['reason'].strip():
                raise ValueError('请选择一个环节并给出理由')
        result = model.ask(policy + '\n\n输出字段 stage、reason。stage 的存储键：' + dump(options)
                           + '\n素材原文与已核对事实：\n' + text, schema, validate)
        return result['stage'], result['reason'].strip()
    # Names listed as fields or attachments in a filing are not, by themselves,
    # evidence that the source discusses the contents of those documents.
    logistics = re.search(r'清关|报关|扣货|退运|申报|物流|报检|海关|放行|进出口', text)
    topic_text = text
    if logistics:
        topic_text = re.sub(r'(?:填写|填报|填好|填入|提交|上传)[^。；;]*?(?=然后|再|并(?:核对|比对|了解|讨论|分析|确认)|[。；;]|$)', '', topic_text)
    hits = [stage for stage, words in KEYWORDS.items() if any(w in topic_text for w in words)]
    # A dosage-form mention in a logistics-only source is not evidence of an
    # ingredient topic; keep it only when the source discusses ingredients.
    if logistics and 'ingredient' in hits and not re.search(r'成分|原料|配方', topic_text):
        hits.remove('ingredient')
    if logistics and 'certificate' in hits and not re.search(r'证书|证件|资质|自由销售证|原产地证|产品检查证书|可食用依据', topic_text):
        hits.remove('certificate')
    if logistics and not hits:
        return 'none', '素材主要讨论报关或物流，未找到可对应的现有环节依据'
    if len(hits) == 1:
        stage = hits[0]
        return stage, '素材提及' + '、'.join(w for w in KEYWORDS[stage] if w in text) + '，对应' + STAGES[stage]
    raise ValueError('环节不明确，请使用模型判断或手动选择')

def stage_script(stage):
    if stage not in STAGES or stage == 'none': raise ValueError('该素材不适用，请选择其他素材或手动修改环节')
    text = (workspace_root() / '.agents/skills/rewrite-wanwuhui-videos/references/环节话术.md').read_text('utf-8-sig')
    n = list(STAGES).index(stage) + 1
    match = re.search(r'(?ms)^## '+str(n)+r'\. .*?(?=^## \d+\. |\Z)', text)
    if not match: raise ValueError('缺少环节话术：'+stage)
    return match.group()

BONDED_ALTERNATIVE = '香港万物荟保健食品工厂熟知不同保税仓对不同成分的监管力度。你把配方和想进的仓告诉我们，我们先给你入仓建议，再往下做。'


def stage_example(stage):
    # The bundled resource is a byte-for-byte copy of the approved five-example source.
    sections = {'bonded':'一', 'label':'二', 'content':'三', 'certificate':'四', 'ingredient':'五', 'ecommerce':'二'}
    if stage not in sections: raise ValueError('该环节没有可用示范')
    text = (workspace_root() / '万物荟/WWHP/run/文案修订/环节版示范五篇_20261201.md').read_text('utf-8-sig')
    match = re.search(r'(?ms)^## '+sections[stage]+r'｜.*?^\*\*预计约.*?\*\*\s*\n\s*(.*?)(?=^---\s*$|\Z)', text)
    if not match: raise ValueError('示范资源缺少对应口播：'+stage)
    scope = '仅借钩子、节奏和写法，不得挪用示范中的任何环节事实或公司能力' if stage == 'ecommerce' else '只借钩子、风险、动作和收尾写法；事实以当前素材与本环节授权话术为准，不照抄或跨环节套用'
    return '【示范口播：'+scope+'】\n'+match.group(1).strip()


def company_quote(stage, script_text=None):
    match = re.search(r'(?ms)^\*\*公司话术\*\*\s*\n\s*>\s*(.+?)(?=\n\s*\n|\n\*\*|\Z)', stage_script(stage) if script_text is None else script_text)
    return re.sub(r'(?m)^>\s*', '', match.group(1)).strip() if match else ''

def ending_issue(stage, text):
    """Conservative lexical check; semantic review remains necessary."""
    if stage not in STAGES or stage == 'none': return '未指定可用环节'
    if '万物荟' not in text: return '须说出万物荟及该环节服务'
    return ''  # 具体服务和收尾衔接由独立复审结合本稿判断。


def certificate_issue(text, body, target):
    names=('自由销售证','产品检查证书','香港原产地证')
    if target and target not in body: return '正文须讲清计划对象里的证书：'+str(target)
    mentioned = [name for name in names if name in body]
    if not mentioned: return '证书稿须讲清相关的具体证书'
    if re.search(r'(?:三证|三张证书|三张必要证书).{0,12}(?:必须|必需|必要|缺一|都要|均要)|三张必要证书|三证缺一|必须.{0,8}(?:生产前|投产前).{0,8}(?:完成|办完)',text): return '不得说每单三证必办或必须生产前办完，按项目和出货方案核对'
    if '自由销售证' in mentioned:
        for clause in re.split(r'[。！？!?；;\n]',text):
            if re.search(r'销售许可|经营许可|销售执照|营业执照',clause) and not re.search(r'不是|不等于|并非|不能当作|不能视为',clause): return '自由销售证不是销售许可或执照，应说明证明产品可在香港合法销售'
    if re.search(r'必须由.{0,6}(?:工厂|厂家).{0,6}(?:协助|申请)|必须.{0,6}(?:工厂|厂家).{0,6}(?:协助|申请)',text): return '不得声称必须由工厂协助申请'
    for clause in re.split(r'[。！？!?；;\n]',text):
        if re.search(r'不能|不作|不予|不敢|不保证|不承诺|无法保证',clause): continue
        if re.search(r'直接(?:就)?卡|否则(?:会|就)|一定(?:会|能)|百分之百|(?:保证|确保|包).{0,12}(?:通过|放行|通关|办成|办下|天内|出证)|(?:被扣|扣货).{0,6}因为',clause): return '不能把风险写成确定发生或保证通过、放行、时长；按具体订单核对'
    if '自由销售证' in mentioned:
        if re.search(r'(?:内地|境内|国内).{0,8}(?:合法销售|销售许可)|(?:合法销售|销售许可).{0,8}(?:内地|境内|国内)',body): return '自由销售证证明在香港合法销售，不证明内地销售许可'
    if '产品检查证书' in mentioned:
        if re.search(r'(?:疗效|治疗|医疗功效|一定清关|保证清关)',body): return '产品检查证书不是医疗功效或必定清关证明'
        if not re.search(r'食环署|食物环境卫生署',body) or not re.search(r'可食用|可以食用|能够食用|能吃',body): return '须说明产品检查证书由食环署出具，作为可食用依据'
    if '香港原产地证' in mentioned:
        if re.search(r'(?:转运|中转).{0,10}(?:原产|原产地)|(?:原产|原产地).{0,10}(?:转运|中转)',body): return '香港转运不等于香港原产地'
        if not re.search(r'(?:证明|确认|表明).{0,14}(?:香港|原产地)|(?:原产地|原产|产地).{0,8}(?:香港|港)|香港.{0,6}原产',body): return '须说明香港原产地证证明产品原产地是香港'
    return ''
