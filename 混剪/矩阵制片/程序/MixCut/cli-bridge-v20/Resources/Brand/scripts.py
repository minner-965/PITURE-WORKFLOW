"""Original segment drafts, two-stage compliance review and balanced combinations."""

from collections import Counter
from itertools import combinations, product
import re
import unicodedata
import hashlib
from factory_endings import ending_route, default_ending, valid_ending, is_factory_brand
from store import TYPES, PROMPTS, dump, policy_key
from model import STRING, arr, obj, one, progress

KINDS = "HME"
LABEL = dict(H="钩子", M="中段", E="结尾")
IDS = [f"{kind}{i}" for kind in KINDS for i in range(1, 6)]
LEVELS = ["pass", "warn", "block"]
RISK = obj(risk_level=one(LEVELS), issues=arr(obj(quote=STRING, reason=STRING, suggestion=STRING)))
HOOKS = ["痛点提问", "对比选择", "场景代入", "反常识", "实物切入", "避坑提醒", "身份代入"]
FOCUSES = ["项目需求与判断条件", "同一规格下的比较", "样品或实际细节核对", "双方分工与资料核对", "项目环节衔接与确认"]


def normalized(text):
    return "".join(c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum())


def seconds(text):
    return len(normalized(text)) / 4.25


def local_check(text, rules, cfg=None):
    hits = []
    # Map each normalized character back to its source position (including full-width %).
    chars, positions = [], []
    for i, c in enumerate(text):
        norm = unicodedata.normalize("NFKC", c).casefold()
        chars.extend(norm)
        positions.extend([i] * len(norm))
    folded = "".join(chars)
    for cat in rules["categories"]:
        for word in cat["words"]:
            needle = unicodedata.normalize("NFKC", word).casefold()
            for match in re.finditer(re.escape(needle), folded):
                a, b = positions[match.start()], positions[match.end() - 1] + 1
                hits.append(
                    {
                        "level": cat["level"],
                        "quote": text[a:b],
                        "category": cat["name"],
                        "position": a,
                        "reason": cat["name"],
                        "suggestion": "删除或改为可以核实的具体表述",
                    }
                )
    brand = (cfg or {}).get("brand", {})
    if "万物荟" in brand.get("name", ""):
        patterns = (r"配方[^。！？!?；;\n]{0,16}(?:批文|批复|审批|批准)",
                    r"(?:批文|批复|审批|批准)[^。！？!?；;\n]{0,12}配方",
                    r"(?:食环署|政府|证书)[^。！？!?；;\n]{0,12}(?:审核|验证|认证)[^。！？!?；;\n]{0,8}配方",
                    r"配方[^。！？!?；;\n]{0,12}(?:食环署|政府|证书)[^。！？!?；;\n]{0,12}(?:审核|验证|认证)",
                    r"(?:每批|每一批|所有批次)[^。！？!?；;\n]{0,8}(?:都有|均有|都配|均配|都会|都附|均附|必有)[^。！？!?；;\n]{0,12}(?:食环署|证书|证明)",
                    r"(?:食物检查证书|自由销售证|原产地证明)[^。！？!?；;\n]{0,16}(?:疗效|治疗效果|功效认证)")
        for pattern in patterns:
            for match in re.finditer(pattern, text):
                hits.append({"level": "block", "quote": match.group(), "category": "证书用途误述",
                             "position": match.start(), "reason": "现有样张不能证明配方获批或产品疗效",
                             "suggestion": "按样张实际内容核对货物、批次和附件，不要声称配方审批或疗效认证"})
        warnings = (r"(?:附件|附录|证书|样张)[^。！？!?；;\n]{0,15}(?:覆盖|包含|涵盖)[^。！？!?；;\n]{0,6}(?:全部|所有)(?:原料|材料|产品)",
                    r"(?:样品|样本)[^。！？!?；;\n]{0,12}(?:包括|包含|涵盖)[^。！？!?；;\n]{0,6}(?:所有|全部)(?:包装|包材)",
                    r"(?:所有|全部)[^。！？!?；;\n]{0,10}(?:包装|文件|单据)[^。！？!?；;\n]{0,18}(?:必须|均须|都有|包含|自行|仅|只)",
                    r"(?:工厂|厂家)[^。！？!?；;\n]{0,8}(?:仅|只)[^。！？!?；;\n]{0,12}(?:提供|负责)",
                    r"(?:必须|只有)[^。！？!?；;\n]{0,15}(?:才可|才能|才可以)(?:生产|出货)")
        for pattern in warnings:
            for match in re.finditer(pattern, text):
                hits.append({"level": "warn", "quote": match.group(), "category": "绝对范围待核实",
                             "position": match.start(), "reason": "涉及全部范围、固定分工或生产前提，现有资料未必支持",
                             "suggestion": "核实具体项目事实，改成向相关方询问实际范围及分工"})
        evidence = unicodedata.normalize("NFKC", dump(brand))
        service_patterns = (
            r"可直接(?:支持)?量产",
            r"(?:我们|工厂|厂家)(?:会|可|将)?[^。！？!?；;，,\n]{0,22}测试[^。！？!?；;，,\n]{0,18}(?:密封性|保质期)",
            r"(?:所有|全部)(?:变更|改动)[^。！？!?；;，,\n]{0,10}(?:书面确认|客户签字)",
            r"由客户签字(?:确认|收尾)?",
            r"(?:每个|所有|各个)关键节点[^。！？!?；;，,\n]{0,12}(?:发送|提供)[^。！？!?；;，,\n]{0,8}进度单",
            r"关键节点实时同步",
            r"(?:我们|工厂|厂家)(?:会|将|可)?[^。！？!?；;，,\n]{0,8}(?:同步)?发送进度单",
        )
        for clause in re.finditer(r"[^。！？!?；;，,\n]+", text):
            source = clause.group()
            if re.search(r"请问|询问|请提供|索取|能否|是否|可否|如何|怎样|请.*(?:确认|核对)|建议.*(?:确认|核对)", source):
                continue
            if clause.end() < len(text) and text[clause.end()] in "？?":
                continue
            for pattern in service_patterns:
                for match in re.finditer(pattern, source):
                    quote = match.group()
                    if unicodedata.normalize("NFKC", quote) in evidence:
                        continue
                    start, end = clause.start() + match.start(), clause.start() + match.end()
                    if any(h["category"] == "服务或分工承诺待核实" and h["position"] <= start
                           and h["position"] + len(h["quote"]) >= end for h in hits):
                        continue
                    hits = [h for h in hits if not (h["category"] == "服务或分工承诺待核实"
                            and start <= h["position"] and end >= h["position"] + len(h["quote"]))]
                    hits.append({"level": "warn", "quote": quote, "category": "服务或分工承诺待核实",
                                 "position": start,
                                 "reason": "品牌资料未明确支持该具体服务、生产条件或分工承诺",
                                 "suggestion": "核实具体项目和双方分工，或改为向对方询问实际安排"})
        for clause in re.finditer(r"[^。！？!?；;\n]+", text):
            source = clause.group()
            if re.search(r"请问|询问|请提供|索取|能否|是否|多少|如何|怎样|问.*(?:产能|温度|材质)", source):
                continue
            if clause.end() < len(text) and text[clause.end()] in "？?":
                continue
            patterns = (r"(?:每小时|小时|时产|产能)[^，,。；;]{0,12}\d[\d,.]*\s*(?:片|粒|袋|盒|瓶|件)",
                        r"(?:[A-Za-z甲乙]厂)[^，,。；;]{0,6}\d[\d,.]*\s*(?:片|粒|袋|盒|瓶|件)" if "产能" in source else r"(?!)",
                        r"\d+(?:\.\d+)?\s*(?:±\s*\d+(?:\.\d+)?)?\s*(?:℃|°C|摄氏度)",
                        r"(?:食品级|食品接触级)[^，,。；;]{0,8}(?:不干胶|标签|包材|包装|材料)",
                        r"(?:可|能|能够|具有)[^，,。；;]{0,4}(?:耐高温|耐低温|耐温)")
            for pattern in patterns:
                for match in re.finditer(pattern, source, re.IGNORECASE):
                    quote = match.group()
                    if unicodedata.normalize("NFKC", quote) in evidence:
                        continue
                    hits.append({"level": "warn", "quote": quote, "category": "工艺或包材声明待核实",
                                 "position": clause.start() + match.start(),
                                 "reason": "品牌资料未提供该具体产能、温度或包材性能依据",
                                 "suggestion": "向相关方核实项目数据和材料证明，或改为询问具体参数"})
    return hits


def review_many(model, items, cfg):
    schema = obj(**{k: RISK for k in items})
    prompt = (PROMPTS / "brand_compliance_review.md").read_text("utf-8-sig") + (
        "逐条审查以下 B 端招商文案。绝对化用语、疾病或人体功效暗示、保证效果、未经证实的资质均须指出。"
        "采购流程、向客户提出问题、建议核对普通产品规格本身合规。只引用该条中实际存在的原话。"
        "risk_level 为 pass、warn 或 block，pass 对应空 issues。每项写原话 quote、理由 reason、修改建议 suggestion。"
        f"\n品牌已核实资料：{dump(cfg['brand'])}\n文案：{dump(items)}"
    )

    def validate(value):
        for key, text in items.items():
            r = value[key]
            if r["risk_level"] not in LEVELS or not isinstance(r["issues"], list):
                raise ValueError("审查结果缺少等级或问题明细")
            if r["risk_level"] != "pass" and not r["issues"]:
                raise ValueError("提醒或禁止须写明原因")
            for issue in r["issues"]:
                if (
                    not issue["quote"]
                    or issue["quote"] not in text
                    or not issue["reason"]
                    or not issue["suggestion"]
                ):
                    raise ValueError(f"{key} 的问题须引用该条原文，并提供修改建议")

    answers = model.ask(prompt, schema, validate)
    result = {}
    for key, text in items.items():
        hits = local_check(text, cfg["rules"], cfg)
        ai = answers[key]
        level = max([ai["risk_level"], *(x["level"] for x in hits)], key=LEVELS.index)
        result[key] = {"level": level, "local": hits, "ai": ai, "policy": policy_key(cfg),
                       "text_hash": hashlib.sha256(text.encode("utf-8")).hexdigest()}
    return result


def unsupported_numeric_claims(text, cfg):
    verified = unicodedata.normalize("NFKC", dump(cfg["brand"]))
    return [claim for claim in re.findall(r"[零一二两三四五六七八九十百千万\d]+\s*(?:个?月|周|天|日|小时|年|元|%|％)", unicodedata.normalize("NFKC", text)) if claim not in verified]


def validate_segment(row, ref, cfg):
    body = row["text"].strip()
    if "贴牌" in unicodedata.normalize("NFKC", body):
        raise ValueError("对外文案不得使用贴牌，请改用成熟配方合作或自有品牌")
    for claim in unsupported_numeric_claims(body, cfg):
        raise ValueError("数字或期限缺少品牌资料依据：" + claim)
    if not body or not row.get("focus") or row.get("shot") not in TYPES or not row.get("hint"):
        raise ValueError("请填写正文、手法或卖点、有效镜头类型及画面建议")
    if row["id"].startswith("E") and is_factory_brand(cfg):
        if not any(valid_ending(body, route) for route in ("risk", "hygiene", "oem")):
            raise ValueError("结尾须明确由香港万物荟保健食品工厂提供相应风险核对、证书协助或全流程代工服务")
    elif row["id"].startswith("E"):
        endings = cfg["brand"]["call_to_action"]
        trimmed = body.rstrip("。！!. \n")
        phrases = sorted({c.rstrip("。！!. ") for c in endings if c.rstrip("。！!. ")}, key=len, reverse=True)
        matches = list(re.finditer("|".join(re.escape(c) for c in phrases), trimmed)) if phrases else []
        if len(matches) != 1 or matches[0].end() != len(trimmed):
            raise ValueError("结尾须且只能在末尾使用一条品牌允许的引导话术")
        neutral = trimmed[:matches[0].start()]
        sentences = [normalized(s) for s in re.split(r"[。！？!?；;]", neutral) if normalized(s)]
        if len(sentences) != len(set(sentences)):
            raise ValueError("结尾包含重复句，请修改")
        if re.search(r"私信|咨询我们|下单|加微|加我|加群|留言|评论区|关注我|点[赞击]|领取|链接", neutral):
            raise ValueError("结尾含有品牌许可清单之外的引导")
    ref_words = normalized("".join(x["text"] for x in ref["cues"]))
    words = normalized(body)
    if any(words[i : i + 14] in ref_words for i in range(len(words) - 13)):
        raise ValueError("与对标原文连续重复 14 字，请改成原创表达")


def bounds(template):
    # All extrema combine to 192..283 characters, or 45.18..66.59 seconds.
    return {"H": (17, 36), "M": (151, 205), "E": (24, 42)}


def middle_duration_fits(row, ref, cfg, generated=()):
    """Check whether a shared ending range can accommodate every known H/M pair."""
    rows = {r["id"]: r for r in ref.get("drafts", [])}
    rows.update({r["id"]: r for r in generated})
    rows[row["id"]] = row
    hooks = [len(normalized(rows[k]["text"])) for k in IDS if k[0] == "H" and k in rows]
    middles = [len(normalized(rows[k]["text"])) for k in IDS if k[0] == "M" and k in rows]
    if len(hooks) != 5:
        return 151 <= len(normalized(row["text"])) <= 205
    endings = [len(normalized(rows[k]["text"])) for k in IDS if k[0] == "E" and k in rows]
    if len(endings) == 5:
        return (min(hooks) + min(middles) + min(endings) >= 192 and
                max(hooks) + max(middles) + max(endings) <= 297)
    floor = max(10, max((len(normalized(c)) for c in cfg["brand"]["call_to_action"]), default=0))
    min_end = max(floor, 192 - min(hooks) - min(middles))
    max_end = 297 - max(hooks) - max(middles)
    return min_end <= max_end and all(min_end <= length <= max_end for length in endings)


def group_plan(kind, t, cfg):
    if kind == "E":
        if is_factory_brand(cfg):
            return [default_ending("risk"), default_ending("hygiene"), default_ending("oem"), default_ending("oem"), default_ending("risk")]
        ctas = cfg["brand"]["call_to_action"]
        return [ctas[i % len(ctas)] for i in range(5)]
    if kind == "M":
        points = cfg["brand"].get("selling_points", [])
        priorities = ((("成熟配方",), ("打样", "样品")),
                      (("剂型", "片剂", "胶囊", "粉剂"), ("包装", "包材")),
                      (("样品", "打样"), ("包材", "包装")),
                      (("标签",), ("单据", "交接", "资料")),
                      (("生产",), ("出货", "交付")))
        plans = []
        for focus, words in zip(FOCUSES, priorities):
            selected = []
            for aliases in words:
                match = next((point for point in points if any(word in point for word in aliases) and point not in selected), None)
                if match:
                    selected.append(match)
            if not selected and points:
                selected = [points[len(plans) % len(points)]]
            plans.append(focus + "；可用已核实卖点：" + "；".join(selected))
        return plans
    hooks = list(HOOKS)
    # Retain the source's opening technique in the five planned angles where identifiable.
    original = str(t["hook"])
    matched = next((h for h in hooks if h[:2] in original or h[2:] in original), None)
    if matched:
        hooks.remove(matched)
        hooks.insert(0, matched)
    return hooks[:5]


def generate_group(model, ref, cfg, kind, keys, previous=None, on_partial=None):
    t = ref["template"]
    low, high = bounds({**t, "total_duration": ref["duration"]})[kind]
    if kind == "E":
        rows = {r["id"]: r for r in ref.get("drafts", [])}
        if all(k in rows for k in IDS if k[0] in "HM"):
            h = [len(normalized(rows[k]["text"])) for k in IDS if k[0] == "H"]
            m = [len(normalized(rows[k]["text"])) for k in IDS if k[0] == "M"]
            low = max(10, 192 - min(h) - min(m))
            high = 297 - max(h) - max(m)
            if low > high:
                raise ValueError("当前钩子和中段无法组合出45–70秒，请先调整文案")
    plans = group_plan(kind, t, cfg)
    ending_fields = ("summary", "basis", "action") if kind == "E" and max(low - len(normalized(x)) for x in plans) > 32 else ("summary", "action")
    fields = {"H": ("opening", "followup"), "M": ("context", "observe", "ask", "compare", "confirm", "next_step", "detail"), "E": ending_fields}[kind]
    text_schema = obj(**{name: STRING for name in fields}, hint=STRING, shot=one(TYPES))
    result, feedback, partial = {}, {}, {}
    for attempt in range(3):
        todo = [key for key in keys if key not in result]
        if not todo:
            break
        progress(f"仿写{LABEL[kind]} {', '.join(todo)}（第 {attempt + 1} 次）")
        closing_angles = ["比较同一需求下的答复", "记录待核对的项目细节", "确认双方各自的下一步", "整理样品与规格的差异", "汇总需要进一步确认的问题"]
        specs = {key: (closing_angles[int(key[1:]) - 1] if kind == "E" else plans[int(key[1:]) - 1]) for key in todo}
        if kind == "E":
            for key in specs:
                cta_size = len(normalized(plans[int(key[1:]) - 1]))
                specs[key] += f"；两句合计 {max(1, low - cta_size)}–{max(1, high - cta_size)} 字"
        brand_input = {k: v for k, v in cfg["brand"].items() if k != "call_to_action"} if kind == "E" else cfg["brand"]
        source = {k: t[k] for k in ("hook", "units", "summary")} if kind == "E" else {k: t[k] for k in ("hook", "units", "ending", "summary")}
        context = {r["id"]: r.get("focus", "") for r in ref.get("drafts", []) if r["id"].startswith("M")} if kind == "E" else {}
        prompt = (PROMPTS / "brand_script_generation.md").read_text("utf-8-sig") + (
            f"撰写原创的中文 B 端招商口播，直接和采购人员说话。各条都是独立可换的{LABEL[kind]}，"
            f"每条去掉标点后 {low} 至 {high} 个汉字，以 {round((low + high) / 2)} 字为目标。"
            "钩子 opening 是8–15字的首句，followup 是自然承接的具体动作或比较条件。"
            "中段分别填写 context、observe、ask、compare、confirm、next_step、detail 七句彼此不同、紧扣同一决定的完整口语句，"
            "每句约22–30字，分别说明背景、观察、询问、比较、确认、下一步及补充细节；不要重复，不要分条编号。"
            "字段只是组织方式，不要每段都用相同的背景、提问或字段名起句；每段只选分配的已核实卖点，与所选结构主题相关时才提证书样张。"
            "让买家知道具体问什么、观察什么、不同答复如何比较；不要虚构从业者经验或客户现象，不编造行业强制流程或工厂承诺。"
            "结尾 summary 和 action 分别写完整的一句判断归纳及买家带走的具体动作，每句约8–16字；不要出现任何私信、咨询、关注、联系或其他引导，系统另加引导。不得虚构任何数字、时限、起订量、证书或资质。"
            "中段由多个具体采购动作组成，写足字数。避免列举功效、宣称额外能力、无依据数字和资质。"
            "以已核实品牌资料为准。shot 为镜头类型，hint 为可实拍的一句话。"
            "钩子分别从采购问题、两个具体选项、"
            "看样现场、纠正常见先后误区、拿起实物这几个角度落笔。每种都要兑现分配的手法。"
            f"\n品牌 {dump(brand_input)}\n口播逐字避用这些词（包括单个『最』字）："
            + dump([w for c in cfg["rules"]["categories"] if c["level"] == "block" for w in c["words"]])
            + f"\n借鉴手法 {dump(source)}"
            f"\n已生成中段 {dump(context)}。逐条角度 {dump(specs)}。须区别于已有版本 {dump({} if kind == 'E' else previous or {})}。"
            f"\n需要纠正 {dump(feedback)}"
        )
        if kind == "E":
            sentence_guide = ("分别写三句：summary概括判断、basis说明具体核对依据、action给采购动作。"
                              if len(fields) == 3 else "分别写两句：summary概括判断、action给采购动作。")
            budgets = {}
            target_high = max(low, min(60, high))
            for key in todo:
                cta_size = len(normalized(plans[int(key[1:]) - 1]))
                lower, upper = max(1, low - cta_size), max(1, target_high - cta_size)
                budgets[key] = {"收束角度": closing_angles[int(key[1:]) - 1], "不含引导总字数": f"{lower}–{upper}",
                                "每句参考字数": f"{lower//len(fields)}–{(upper + len(fields)-1)//len(fields)}"}
            prompt = ("使用简体中文，面向有项目的跨境采购，围绕中段角度的同一个采购决定写原创收尾。"
                      + sentence_guide + "每句完整自然、提供不同信息，避免重复，不编造服务承诺、数字、资质或功效。"
                      "结构模板只用于借鉴表达结构，不是品牌事实依据；仅品牌资料明确支持的事实可作陈述，其他内容只作为采购核对问题。"
                      "不写私信、咨询、关注、联系等引导，引导由程序另加。shot为有效镜头类型，hint为可实拍画面建议。"
                      f"\n品牌资料 {dump(brand_input)}\n结构主题 {dump(source)}\n中段角度（不代表已证实事实） {dump(context)}"
                      f"\n各条要求 {dump(budgets)}\n纠正意见 {dump(feedback)}")
            for cta in sorted(cfg["brand"]["call_to_action"], key=len, reverse=True):
                prompt = prompt.replace(cta, "[引导由程序另加]")
        schemas = {}
        for key in todo:
            if key in partial:
                schemas[key] = obj(**{name: STRING for name in partial[key]["bad"]})
            else:
                schemas[key] = text_schema
        repair_spec = {key: {"角度": specs[key], "仅重写字段": partial[key]["bad"],
                            "邻近背景": next((partial[key]["data"][name] for name in fields
                                          if name not in partial[key]["bad"]), "")}
                       for key in todo if key in partial}
        if repair_spec and len(repair_spec) == len(todo):
            prompt = ("用简体中文为跨境采购写原创口播。每个指定字段只写一句完整自然的话，约18–26字，"
                      "写采购人员可执行的核对动作或提出的问题，不得虚构数量、期限、未经核实的事实或承诺。"
                      "不复述其他字段，不添加镜头或解释。只返回指定JSON字段。"
                      f"\n品牌资料：{dump(brand_input)}\n需要重写：{dump(repair_spec)}")
        elif repair_spec:
            prompt += "\n部分段落只重写指定字段，每字段一句采购动作，不虚构数量或期限：" + dump(repair_spec)
        answer = model.ask(prompt, obj(**schemas))
        accepted = {}
        for key in todo:
            v = answer[key]
            repair_fields = partial[key]["bad"] if key in partial else []
            if key in partial and isinstance(v, dict):
                v = {**partial[key]["data"], **{name: v[name] for name in repair_fields if name in v}}
            if not isinstance(v, dict) or not all(
                isinstance(v.get(k), str) and v[k].strip() for k in (*fields, "shot", "hint")
            ):
                feedback[key] = "请填写完整正文、shot 和 hint"
                continue
            active_fields = fields
            if kind == "M":
                bad = [name for name in fields if unsupported_numeric_claims(v[name], cfg)]
                if bad:
                    first_bad = min(fields.index(name) for name in bad)
                    retained = fields[:first_bad]
                    text = "。".join(v[name].strip().rstrip("。！？!? ") for name in retained)
                    last = v[retained[-1]].strip() if retained else ""
                    can_trim = (first_bad >= len(fields) - 2 and len(retained) >= 5 and
                                len(normalized(text)) >= 90 and not last.endswith((",", "，", ":", "：", "、")) and
                                not re.search(r"(?:如下|包括|分别|例如|比如|以下|接下来)\s*[：:，,。]?$", last) and
                                bool(re.search(r"核对|比较|确认|询问|请|看看|记录|对照|提供|规格|样品", text)) and
                                middle_duration_fits({"id": key, "text": text}, ref, cfg, [*result.values(), *accepted.values()]))
                    if can_trim:
                        active_fields = retained
                    else:
                        partial[key] = {"data": v, "bad": bad}
                        feedback[key] = "以下字段含未经核实的数字或期限，仅重写这些字段：" + "、".join(bad)
                        continue
                if repair_fields:
                    sentences = [normalized(s) for name in fields for s in re.split(r"[。！？!?；;]", v[name]) if normalized(s)]
                    if len(sentences) != len(set(sentences)):
                        feedback[key] = "返工字段重复了保留的句子，请只重写该字段"
                        continue
                partial.pop(key, None)
            row = {
                "id": key,
                "text": "".join(v[k].strip() if v[k].strip().endswith(("。", "！", "？", "!", "?"))
                                else v[k].strip().rstrip("；; ") + "。" for k in active_fields),
                **{k: v[k].strip() for k in ("shot", "hint")},
                "focus": closing_angles[int(key[1:]) - 1] if kind == "E" else specs[key],
                "status": "待审批",
                "review": None,
            }
            row["hint"] = re.sub(r"^(?:镜头\s*[:：]\s*)+", "", row["hint"]).strip()
            for old, replacement in (("最关心的是", "想核对的是"), ("最关心", "关注"), ("最后", "收尾时"), ("最终", "收尾时")):
                row["text"] = row["text"].replace(old, replacement)
            if kind == "E":
                cta = plans[int(key[1:]) - 1].rstrip("。！!. ")
                options = []
                for mask in range(1 << (len(fields) - 1)):
                    chosen = [name for i, name in enumerate(fields[:-1]) if mask & (1 << i)] + ["action"]
                    first = v[chosen[0]].strip()
                    if re.match(r"^(?:再|然后|接着|因此|所以|这样|同时|这|那|该|其|上述|前述|它|确认后|收到后|完成后|核对后|随后)", first):
                        continue
                    text = "".join(v[name].strip() if v[name].strip().endswith(("。", "！", "？", "!", "?"))
                                   else v[name].strip().rstrip("；; ") + "。" for name in chosen) + cta + "。"
                    for old, replacement in (("最关心的是", "想核对的是"), ("最关心", "关注"), ("最后", "收尾时"), ("最终", "收尾时")):
                        text = text.replace(old, replacement)
                    size = len(normalized(text))
                    if low <= size <= high:
                        try:
                            validate_segment({**row, "text": text}, ref, cfg)
                            if any(hit["level"] == "block" for hit in local_check(text, cfg["rules"], cfg)):
                                continue
                        except ValueError:
                            continue
                        options.append((abs(size - (low + max(low, min(60, high))) / 2), -len(chosen), text))
                row["text"] = min(options)[2] if options else row["text"].rstrip("。") + "。" + cta + "。"
            # If a middle runs long, keep whole sentences, preserving an already coherent passage.
            if kind == "M" and len(normalized(row["text"])) > high:
                sentences = re.findall(r"[^。！？!?]+[。！？!?]?", row["text"])
                for end in range(len(sentences) - 1, 0, -1):
                    shortened = "".join(sentences[:end])
                    if low <= len(normalized(shortened)) <= high:
                        row["text"] = shortened
                        break
            size = len(normalized(row["text"]))
            try:
                if kind == "M":
                    sentences = [normalized(s) for s in re.split(r"[。！？!?；;]", row["text"]) if normalized(s)]
                    if len(sentences) != len(set(sentences)):
                        raise ValueError("中段包含重复句，请改写")
                if kind == "H" and not 8 <= len(normalized(v["opening"])) <= 15:
                    raise ValueError("钩子首句须为8–15字")
                validate_segment(row, ref, cfg)
                blocked = [
                    x["quote"] for x in local_check(row["text"], cfg["rules"], cfg) if x["level"] == "block"
                ]
                if blocked:
                    raise ValueError("删除禁止词：" + "、".join(blocked) + "。原稿：" + row["text"])
                fits = middle_duration_fits(row, ref, cfg, [*result.values(), *accepted.values()]) if kind == "M" else low <= size <= high
                if not fits:
                    message = "无法与现有段落及可用结尾组成全部45–70秒" if kind == "M" else f"目标 {low}–{high} 字"
                    raise ValueError(f"当前为 {size} 字，{message}。原稿：{row['text']}")
                accepted[key] = row
            except ValueError as exc:
                feedback[key] = str(exc)
        if accepted:
            progress("逐段进行品牌词库和 AI 合规检查")
            reviews = review_many(model, {k: v["text"] for k, v in accepted.items()}, cfg)
            for key, row in list(accepted.items()):
                if reviews[key]["level"] == "block":
                    feedback[key] = "合规审查未通过：" + dump(reviews[key])
                    del accepted[key]
                    continue
                row["review"] = reviews[key]
                row["seconds"] = round(seconds(row["text"]), 2)
            if on_partial and accepted:
                on_partial(accepted)
            result.update(accepted)
    if set(result) != set(keys):
        raise ValueError("部分段落在两次重写后仍未通过校验，请重试：" + dump({k: v for k, v in feedback.items() if k not in result}))
    return result


def approval(row, ref, cfg, skip_group=False):
    require_brand(cfg)
    if row.get("status") == "已驳回":
        raise ValueError("已驳回的段落须先重写或编辑并重新审查")
    validate_segment(row, ref, cfg)
    r = row.get("review") or {}
    if (r.get("policy") != policy_key(cfg) or r.get("level") not in ("pass", "warn")
            or r.get("text_hash") != hashlib.sha256(row["text"].encode("utf-8")).hexdigest()):
        raise ValueError("请先按当前品牌和词库复审，并修改禁止项")
    if any(h["level"] == "block" for h in local_check(row["text"], cfg["rules"], cfg)):
        raise ValueError("文案含禁止词，无法通过")
    if not skip_group:
        validate_group_row(row, ref, cfg, check_duration=False)
    row["status"] = "已通过"


def validate_group_row(row, ref, cfg, *, check_duration=True):
    """Apply the generation plan to edits and approvals as well as generation."""
    kind = row["id"][0]
    for other in ref.get("drafts", []):
        if other["id"] != row["id"] and other["id"][0] == kind:
            if normalized(other["text"]) == normalized(row["text"]):
                raise ValueError(f"{row['id']} 与 {other['id']} 文案重复")
            if kind != "E" and other.get("focus") == row["focus"]:
                raise ValueError(f"{row['id']} 与 {other['id']} 的手法或卖点重复")
    rows = {r["id"]: r for r in ref.get("drafts", [])}
    rows[row["id"]] = row
    if check_duration and set(rows) == set(IDS):
        for keys in product(*(tuple(k for k in IDS if k[0] == group) for group in KINDS)):
            if not 45 <= combo_seconds(keys, rows) <= 70:
                raise ValueError(f"{'-'.join(keys)} 时长不在 45–70 秒，须调整文案")


def require_brand(cfg):
    if not cfg["enabled"]:
        raise ValueError("请先核实品牌资料，勾选「已核实并启用」并保存")


def ensure_factory_variants(model, rows, cfg, previous=None):
    """Create and review missing route versions; retain existing reviewed texts verbatim."""
    if not is_factory_brand(cfg):
        return
    routes = {ending_route(row["text"]) for row in rows.values() if row["id"].startswith("M")}
    pending = {}
    for key, row in rows.items():
        if not key.startswith("E"):
            continue
        variants = dict((previous or {}).get(key, {}).get("variants", {}))
        variants.update(row.get("variants", {}))
        for route in routes:
            if valid_ending(row["text"], route) or route in variants:
                continue
            text = default_ending(route)
            hooks = [len(normalized(v["text"])) for v in rows.values() if v["id"].startswith("H")]
            middles = [len(normalized(v["text"])) for v in rows.values() if v["id"].startswith("M")]
            if len(hooks) == 5 and middles:
                minimum = 192 - min(hooks) - min(middles)
                maximum = 297 - max(hooks) - max(middles)
                for prefix in ("先把项目需要核对的事项整理清楚。", "再对照需求逐项确认。"):
                    if len(normalized(text)) >= minimum:
                        break
                    text = prefix + text
                if not minimum <= len(normalized(text)) <= maximum:
                    raise ValueError(f"{key} 的 {route} 结尾无法满足时长，请调整中段或手动编辑")
            variant = {"text": text, "focus": row["focus"], "shot": row["shot"],
                       "hint": row["hint"], "status": "待审批", "seconds": round(seconds(text), 2)}
            pending[f"{key}_{route}"] = (variant, key, route)
            variants[route] = variant
        if variants:
            row["variants"] = variants
    if pending:
        reviews = review_many(model, {k: v[0]["text"] for k, v in pending.items()}, cfg)
        for key, (variant, _, _) in pending.items():
            if reviews[key]["level"] == "block":
                raise ValueError("自动结尾版本合规审查未通过，请手动修改：" + key)
            variant["review"] = reviews[key]


def combo_ending_route(keys, drafts):
    return ending_route(drafts[keys[1]]["text"])


def combo_drafts(keys, drafts, ending_variant=None):
    """Resolve the exact separately reviewed ending for the middle's topic."""
    rows = dict(drafts)
    ending = rows[keys[2]]
    variants = ending.get("variants", {})
    if variants:
        route = ending_variant or ending_route(rows[keys[1]]["text"])
        if route in variants and not valid_ending(ending.get("text", ""), route):
            rows[keys[2]] = {**ending, **variants[route]}
    if ending_variant and (not valid_ending(rows[keys[2]].get('text',''),ending_variant) or rows[keys[2]].get('status')!='已通过'):
        raise ValueError('指定结尾版本尚未通过审批')
    return rows


def combo_seconds(keys, drafts):
    drafts = combo_drafts(keys, drafts)
    return sum(seconds(drafts[k]["text"]) for k in keys)


def approved_pool(ref, cfg):
    require_brand(cfg)
    rows = {r["id"]: r for r in ref["drafts"]}
    if set(rows) != set(IDS):
        raise ValueError("需要完整的 5 个钩子、5 个中段和 5 个结尾")
    factory = is_factory_brand(cfg)
    for r in rows.values():
        if factory and r["id"].startswith("E"):
            continue
        if r["status"] != "已通过" or (r.get("review") or {}).get("policy") != policy_key(cfg):
            raise ValueError(f"{r['id']} 尚未通过当前版本审批")
        approval(r, ref, cfg)
    if factory:
        routes = {ending_route(r["text"]) for r in rows.values() if r["id"].startswith("M")}
        for r in rows.values():
            if not r["id"].startswith("E"):
                continue
            for route in routes:
                candidate = (r if valid_ending(r.get("text", ""), route)
                             else {**r, **r.get("variants", {}).get(route, {})})
                if candidate.get("status") != "已通过" or not valid_ending(candidate.get("text", ""), route):
                    raise ValueError(f"{r['id']} 的 {route} 结尾尚未通过审批")
                approval(candidate, ref, cfg, skip_group=True)
    for kind in KINDS:
        group = [r for r in rows.values() if r["id"][0] == kind]
        if len({normalized(r["text"]) for r in group}) != 5 or (
            kind != "E" and len({r["focus"] for r in group}) != 5
        ):
            raise ValueError(f"{LABEL[kind]}存在重复文案或角度")
    for triplet in product(*(tuple(k for k in IDS if k[0] == kind) for kind in KINDS)):
        d = combo_seconds(triplet, rows)
        if is_factory_brand(cfg):
            resolved = combo_drafts(triplet, rows)
            route = ending_route(rows[triplet[1]]["text"])
            if not valid_ending(resolved[triplet[2]]["text"], route):
                raise ValueError(f"{triplet[2]} 缺少适配 {triplet[1]} 的结尾")
    return rows


def make_original_pairs(ref, pairs):
    """Bind explicitly confirmed compatibility to current text and check feasibility."""
    rows = {row["id"]: row for row in ref.get("drafts", [])}
    expected = [k for k in IDS if k[0] in "HM"]
    if any(k not in rows or not isinstance(rows[k].get("text"), str) for k in expected):
        raise ValueError("需要完整的钩子和中段才能确认配对")
    mapping = {"version": 1, "text_hashes": {k: hashlib.sha256(rows[k]["text"].encode("utf-8")).hexdigest() for k in expected}, "pairs": pairs}
    select_combos(["配对校验"], {**ref, "original_pairs": mapping})
    return mapping


def pair_map(ref):
    """Return validated declared H/M compatibility; old references remain unrestricted."""
    mapping = ref.get("original_pairs") if ref else None
    if mapping is None:
        return None
    if not isinstance(mapping, dict):
        raise ValueError("配对关系无效，请重新确认配对")
    rows = {row["id"]: row for row in ref.get("drafts", [])}
    expected = [k for k in IDS if k[0] in "HM"]
    hashes = mapping.get("text_hashes", {})
    if mapping.get("version") != 1 or not isinstance(hashes, dict) or any(k not in rows or hashes.get(k) != hashlib.sha256(rows[k]["text"].encode("utf-8")).hexdigest() for k in expected):
        raise ValueError("钩子或中段已修改，配对关系已失效，请重新确认配对")
    pairs = mapping.get("pairs", {})
    if not isinstance(pairs, dict) or set(pairs) != set(expected[:5]) or any(not isinstance(v, list) or not v or any(not isinstance(m, str) or m not in expected[5:] for m in v) or len(v) != len(set(v)) for v in pairs.values()):
        raise ValueError("配对关系不完整，请重新确认配对")
    return pairs


def measured_combo(keys, voice, drafts, ending_variant=None):
    """Measure approved cached voice, including onsite natural boundaries."""
    import json
    from store import DATA, fingerprint
    from factory_auto import root,voice_alternatives
    from voice_timeline import pcm,join
    from render import voice_lines
    actual=combo_drafts(keys,drafts,ending_variant); alternatives=voice_alternatives();groups=[]
    for key in keys:
        group=[]
        for text in voice_lines(actual[key]['text']):
            file=alternatives.get((voice,text)) or DATA/'voice-cache'/(fingerprint(['cosyvoice-q8-v1',voice,text])+'.wav')
            if not file.is_file():raise ValueError('缺少真实同文配音，请先准备：'+text)
            group.append(pcm(file))
        groups.append(group)
    rules=json.loads((root()/'project/work/wanwuhui_1125/制作规则.json').read_text('utf-8-sig'))
    p=rules['zhenzhen_production']['pacing']
    audio,_,_=join(groups,lead=p['lead_seconds'],tail=p['tail_seconds'],target=p['pause_review']['targets']['sentence'])
    return len(audio)/2/24000


def select_measured_combos(voices,ref):
    drafts={x['id']:x for x in ref['drafts']};mapping=pair_map(ref)
    edges=[(f'H{h}',f'M{m}') for h in range(1,6) for m in range(1,6) if mapping is None or f'M{m}' in mapping[f'H{h}']]
    options={}
    for h,m in edges:
        choices=[]
        for e in (f'E{i}' for i in range(1,6)):
            from factory_planner import missing_visuals
            original=combo_drafts([h,m,e],drafts)[e]
            variants=[None]
            if missing_visuals([{'cues':[{'text':original['text']}]}]):
                candidate=drafts[e].get('variants',{}).get('hygiene',{})
                if candidate.get('status')=='已通过' and valid_ending(candidate.get('text',''),'hygiene'): variants=['hygiene']
                else:variants=[]
            for variant in variants:
                for voice in voices:
                    duration=measured_combo([h,m,e],voice,drafts,variant)
                    if 45<=duration<=70:choices.append((e,voice,duration,variant))
        options[(h,m)]=choices
    # The standard balanced design is a fast path when all its measured clips fit.
    standard=[]
    for h in range(5):
        for off in range(3):
            m=(h+off)%5;e=(h+m)%5; H=f'H{h+1}';M=f'M{m+1}';E=f'E{e+1}'
            voice=voices[len(standard)%len(voices)]
            match=next(((d,variant) for k,v,d,variant in options.get((H,M),[]) if k==E and v==voice),None)
            if match is None:standard=[];break
            standard.append({'keys':[H,M,E],'voice':voice,'measured_seconds':round(match[0],4),**({'ending_variant':match[1]} if match[1] else {})})
        if not standard:break
    if len(standard)==15:
        validate_selection(standard,ref,measured=True)
        return standard
    edges.sort(key=lambda hm:len(options[hm]))
    for max_voice in range((15+len(voices)-1)//len(voices),16):
        result=[]
        def assign(index):
            if len(result)==15:return all(any(x['voice']==v for x in result) for v in voices)
            if index==len(edges) or len(result)+len(edges)-index<15:return False
            h,m=edges[index]
            if sum(x['keys'][0]==h for x in result)<3 and sum(x['keys'][1]==m for x in result)<3:
                for e,voice,duration,variant in options[(h,m)]:
                    if sum(x['keys'][2]==e for x in result)>=3 or sum(x['voice']==voice for x in result)>=max_voice:continue
                    if any(x['keys'][2]==e and (x['keys'][0]==h or x['keys'][1]==m) for x in result):continue
                    result.append({'keys':[h,m,e],'voice':voice,'measured_seconds':round(duration,4),**({'ending_variant':variant} if variant else {})})
                    if assign(index+1):return True
                    result.pop()
            return assign(index+1)
        if assign(0):
            validate_selection(result,ref,measured=True)
            return result
    raise ValueError('真实配音下没有满足45–70秒、每段三次和去重约束的15组，请调整已审稿件或补录自然读法')


def select_combos(voices, ref=None, *, measured=False):
    if measured and ref is not None and voices and all(v in ("杨平","真真") for v in voices):
        return select_measured_combos(voices,ref)
    pairs = pair_map(ref)
    if pairs is not None:
        edges = [(h, m) for h in sorted(pairs) for m in pairs[h]]
        # Select 15 distinct compatible edges and assign endings without reusing
        # any hook/ending or middle/ending pair.
        result = []
        def assign(index):
            if len(result) == 15:
                return True
            if index == len(edges) or len(result) + len(edges) - index < 15:
                return False
            h, m = edges[index]
            for e in (f"E{i}" for i in range(1, 6)):
                if sum(e == r["keys"][2] for r in result) >= 3:
                    continue
                if all(not (e == r["keys"][2] and (h == r["keys"][0] or m == r["keys"][1])) for r in result):
                    result.append({"keys": [h, m, e], "voice": voices[len(result) % len(voices)]})
                    if assign(index + 1):
                        return True
                    result.pop()
            return assign(index + 1)
        if not assign(0):
            raise ValueError("有效配对不足以生成 15 条互不重复的组合，请调整配对")
        validate_selection(result, ref)
        return result
    rows = []
    for h in range(5):
        for offset in range(3):
            m = (h + offset) % 5
            e = (h + m) % 5
            rows.append(
                {"keys": [f"H{h + 1}", f"M{m + 1}", f"E{e + 1}"], "voice": voices[len(rows) % len(voices)]}
            )
    return rows


def validate_selection(rows, ref=None, *, measured=False):
    if len(rows) != 15 or any(
        len(r["keys"]) != 3 or any(k not in IDS or k[0] != s for k, s in zip(r["keys"], KINDS)) for r in rows
    ):
        raise ValueError("需要 15 个有效的钩子、中段、结尾组合")
    pairs = pair_map(ref)
    if pairs is not None:
        for row in rows:
            h, m, _ = row["keys"]
            if m not in pairs[h]:
                raise ValueError(f"{h} 与 {m} 不在已确认的配对中，请换一组")
    for a, b in combinations(rows, 2):
        if len(set(a["keys"]) & set(b["keys"])) > 1:
            raise ValueError("该替换会导致两条组合有两段相同，请换一组")
    counts=Counter(k for r in rows for k in r['keys'])
    if any(counts[k]!=3 for k in IDS):raise ValueError('每个钩子、中段、结尾须各使用三次')
    if measured and ref is not None and all(r.get('voice') in ('杨平','真真') for r in rows):
        drafts={x['id']:x for x in ref['drafts']}
        for row in rows:
            d=measured_combo(row['keys'],row['voice'],drafts,row.get('ending_variant'))
            if not 45<=d<=70:raise ValueError(f"{'-'.join(row['keys'])} 实际旁白 {d:.2f} 秒，不在45–70秒")
    return counts
