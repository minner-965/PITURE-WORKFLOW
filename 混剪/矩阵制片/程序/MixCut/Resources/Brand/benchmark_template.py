"""Appendix B.1 schema, timing invariants and the existing desktop editor projection."""

import math
import copy
import json
import re
import sys
from pathlib import Path

from model import NUMBER, STRING, arr, obj, one

sys.path.insert(0, str(Path(__file__).with_name("vendor") / "fastjsonschema-2.21.2-py3-none-any.whl"))
import fastjsonschema


TECHNIQUES = ["反常识", "提问", "数字冲击", "痛点直击", "悬念", "对比反差", "身份代入", "福利诱导", "其他"]
TEXT = {**STRING, "minLength": 1}
SCHEMA = obj(
    name=TEXT, total_duration=NUMBER,
    hook=obj(start=NUMBER, end=NUMBER, techniques={**arr(one(TECHNIQUES)), "minItems": 1, "uniqueItems": True}, pattern=TEXT),
    middle={**arr(obj(start=NUMBER, end=NUMBER, purpose=TEXT, visual_type=TEXT, pattern=TEXT)), "minItems": 1},
    ending=obj(start=NUMBER, end=NUMBER, cta_type=TEXT, pattern=TEXT),
    rhythm=obj(avg_shot_seconds=NUMBER, subtitle_style=TEXT, has_presenter={"type": "boolean"}),
    summary=TEXT,
)
_check = fastjsonschema.compile(SCHEMA)


def validate(value, duration):
    try:
        _check(value)
    except fastjsonschema.JsonSchemaException as exc:
        raise ValueError("结构模板格式错误：" + exc.message) from exc
    if any(not s.strip() for s in strings(value)):
        raise ValueError("模板文字不能为空")
    if not math.isfinite(value["total_duration"]) or abs(value["total_duration"] - duration) > 0.00001:
        raise ValueError(f"模板总时长应为 {duration} 秒")
    cursor = 0.0
    for part in [value["hook"], *value["middle"], value["ending"]]:
        a, b = part["start"], part["end"]
        if not all(map(math.isfinite, [a, b])) or abs(a - cursor) > 0.00001 or b <= a or b > duration + 0.00001:
            raise ValueError(f"时间轴需连续、无重叠。上一段结束于 {cursor} 秒，当前段为 {a}–{b} 秒")
        cursor = b
    if abs(cursor - duration) > 0.00001 or not (0 < value["rhythm"]["avg_shot_seconds"] <= duration + 0.00001):
        raise ValueError("片尾及平均镜头时长须匹配原片")
    return value


def strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, (dict, list)):
        for child in node.values() if isinstance(node, dict) else node:
            yield from strings(child)


def abstract_source_details(structure, ref, cues, model):
    """Remove source-specific wording from generated analysis, preserving its timeline."""
    result = copy.deepcopy(structure)
    normalize = lambda text: re.sub(r'[^\w\u4e00-\u9fff]', '', str(text)).casefold()
    texts = [str(c.get('text', '')) for c in cues if isinstance(c, dict)]
    source = normalize(''.join(texts))
    # Identify candidate proper names only where the source identifies an
    # organisation by an attribution phrase, not from ordinary topic words.
    names = set()
    for text in texts:
        match = re.search(r'^([\u4e00-\u9fffA-Za-z0-9]{3,16})(?:专注|主营|旗下|有限公司)', text)
        if match:
            candidate = match.group(1)
            candidate = re.sub(r'^(?:广东|广西|香港|澳门|北京|上海|天津|重庆|浙江|江苏|福建|山东|河南|河北|湖南|湖北|四川|深圳|广州)', '', candidate)
            if len(candidate) >= 3:
                names.add(normalize(candidate))
    # A short category such as “生产能力” is not a quotation. Seven consecutive
    # characters is long enough to catch a partial quote across subtitle breaks.
    def unsafe(text):
        value = normalize(text)
        if any(name in value for name in names):
            return True
        if len(value) >= 7 and any(value[i:i+7] in source for i in range(len(value)-6)):
            return True
        for number in re.findall(r'\d+(?:\.\d+)?\s*(?:%|％|年|家|款|粒|瓶|万|亿)', text):
            if normalize(number) in source:
                return True
        # Quoted source fragments can be shorter than seven characters.
        for quote in re.findall(r'[“‘「『](.*?)[”’」』]', text):
            q = normalize(quote)
            if len(q) >= 5 and q in source:
                return True
        return False

    methods = '、'.join(result['hook']['techniques'])
    title = normalize(ref.get('title', ''))
    name = normalize(result['name'])
    if unsafe(result['name']) or (len(title) >= 7 and name == title):
        parts = re.split(r'[｜|—–：:]', result['name'])
        generic = parts[-1].strip() if len(parts) > 1 else ''
        result['name'] = generic if generic and len(generic) < 12 and not unsafe(generic) else f'{methods}结构模板'
    fields = [(result['hook'], 'pattern', f'运用{methods}引出主题，吸引观众关注。'),
              (result['ending'], 'cta_type', '收束方式'),
              (result['ending'], 'pattern', '以结尾收束主题，完成内容闭环。'),
              (result, 'summary', '按开场引入、主体展开和结尾收束组织内容。'),
              (result['rhythm'], 'subtitle_style', '待核实')]
    for part in result['middle']:
        purpose = part['purpose'] if not unsafe(part['purpose']) else ''
        visual = part['visual_type'] if not unsafe(part['visual_type']) else ''
        fields.extend([(part, 'purpose', f'通过{visual}支撑主题。' if visual else '支撑主体论点。'),
                       (part, 'visual_type', '相关场景展示'),
                       (part, 'pattern', f'通过{visual}，{purpose}。' if visual and purpose else
                        f'围绕{purpose}展开。' if purpose else f'通过{visual}支撑主题。' if visual else '围绕主题展开说明。')])
    flagged = [(parent, key, fallback) for parent, key, fallback in fields if unsafe(parent[key])]
    if not flagged:
        return result
    keys = [f'field_{i}' for i in range(len(flagged))]
    originals = {k: parent[key] for k, (parent, key, _) in zip(keys, flagged)}
    schema = obj(**{k: TEXT for k in keys})
    try:
        rewritten = model.ask('将以下分析字段改写为可复用的叙事手法，保留各字段作用；'
                              '禁止复述原片原句、品牌、具体数字、产品或独有事实。只改写所给字段。\n'
                              + json.dumps(originals, ensure_ascii=False), schema)
    except Exception:
        rewritten = {}
    for k, (parent, key, fallback) in zip(keys, flagged):
        value = rewritten.get(k, '') if isinstance(rewritten, dict) else ''
        parent[key] = value.strip() if isinstance(value, str) and value.strip() and not unsafe(value) else fallback
    return result


def editor(value, presenter_known):
    hook, ending, rhythm = value["hook"], value["ending"], value["rhythm"]
    return dict(name=value["name"], summary=value["summary"], hook_end=hook["end"], ending_start=ending["start"],
                hook="、".join(hook["techniques"]) + " · " + hook["pattern"],
                ending=ending["cta_type"] + " · " + ending["pattern"],
                units=[dict(purpose=u["purpose"], visual=u["visual_type"], pattern=u["pattern"],
                            start=u["start"], end=u["end"], weight=round(u["end"] - u["start"], 6))
                       for u in value["middle"]],
                rhythm=rhythm["subtitle_style"], avg_shot_seconds=rhythm["avg_shot_seconds"],
                has_presenter=rhythm["has_presenter"] if presenter_known else None)


def from_editor(t, duration, avg):
    methods, _, hook = t["hook"].partition(" · ")
    cta, _, ending = t["ending"].partition(" · ")
    techniques = [tag for tag in TECHNIQUES if tag in methods] or ["其他"]
    return validate(dict(
        name=t["name"], total_duration=duration,
        hook=dict(start=0, end=t["hook_end"], techniques=techniques, pattern=hook or t["hook"]),
        middle=[dict(start=u["start"], end=u["end"], purpose=u["purpose"],
                     visual_type=u["visual"], pattern=u["pattern"]) for u in t["units"]],
        ending=dict(start=t["ending_start"], end=duration, cta_type=cta, pattern=ending or cta),
        rhythm=dict(avg_shot_seconds=avg, subtitle_style=t["rhythm"], has_presenter=t.get("has_presenter") is True),
        summary=t["summary"]), duration)
