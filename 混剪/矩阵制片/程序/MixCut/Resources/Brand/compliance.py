import re, unicodedata, hashlib
from store import PROMPTS, dump, policy_key
from model import STRING, arr, obj, one
LEVELS = ["pass", "warn", "block"]
RISK = obj(risk_level=one(LEVELS), issues=arr(obj(quote=STRING, reason=STRING, suggestion=STRING)))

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
    if any(name in brand.get("name", "") for name in ("万物荟", "萬物薈")):
        from factory_product_scope import excluded_terms
        for word in excluded_terms(text):
            for match in re.finditer(re.escape(word),text,re.IGNORECASE):
                hits.append({'level':'block','quote':match.group(),'category':'四剂型范围','position':match.start(),
                             'reason':'当前项目仅制作片剂、软胶囊、硬胶囊和粉剂（含粉剂条包）',
                             'suggestion':'改用已核实的当前剂型和工序'})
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


def review_many(model, items, cfg, authorized_context=None):
    schema = obj(**{k: RISK for k in items})
    prompt = (PROMPTS / "brand_compliance_review.md").read_text("utf-8-sig") + (
        "逐条审查以下 B 端招商文案。绝对化用语、疾病或人体功效暗示、保证效果、未经证实的资质均须指出。"
        "采购流程、向客户提出问题、建议核对普通产品规格本身合规。只引用该条中实际存在的原话。"
        "risk_level 为 pass、warn 或 block，pass 对应空 issues。每项写原话 quote、理由 reason、修改建议 suggestion。"
        f"\n品牌已核实资料：{dump(cfg['brand'])}\n各稿已授权环节话术（逐稿对应，非对标事实）：{dump(authorized_context or {})}\n文案：{dump(items)}"
        "按对应授权话术核对服务，不要将有依据的服务误判为无依据承诺；明确条件下的可能风险不是已发生案例或保证。不得臆测业绩；只报告有具体问题的句子。"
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



def require_brand(cfg):
    if not cfg.get("enabled"):
        raise ValueError("请先核实品牌资料，勾选已核实并启用")


def stage_policy(cfg):
    """仅为新环节正文选择词库，不改变调用方或全局配置。"""
    from copy import deepcopy
    result = deepcopy(cfg)
    if isinstance(result.get('brand'), dict):
        result['brand'].pop('call_to_action', None)
    result['rules'] = {'version': 1, 'categories': [{'name':'品牌用语','level':'block','words':['贴牌']}]}
    return result
