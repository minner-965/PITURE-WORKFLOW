"""Model-written publishing copy bound to the complete, approved narration."""
import hashlib
import json
import re
from contextlib import redirect_stdout
import sys

from compliance import local_check
from crossborder import skill_rule, warnings as crossborder_warnings
from writing_model import open_writer

POLICY = '完整口播发布资料-v3'
MANUAL = '人工编辑'
GENERIC_TOPICS = {'平台', '类目', '批次', '配料', '签发人', '收件方', '成分', '产品', '工厂'}
DEFINITE_SHIPMENT_BLOCK = re.compile(r'(?:无法|不能|没法)(?:继续)?(?:发货|出货|通关|清关|入仓)|(?:发不出|出不了)货')
ISSUER_ACCEPTANCE = re.compile(r'(?:签发|出证)(?:人|方|机构)[^，。；！？,;!?]{0,12}?(?:认不认|是否认可|能否认可|是否接受|能否接受|会不会认可)')
DOSAGE_FORMS = re.compile(r'软胶囊|硬胶囊|胶囊|粉剂|片剂')


EXAMPLES = [
 {'source_hash':'6ef80f3b19527ec2f351fec81a9bb7527af919a9e44a85e57681045b973aa28f','title':'详情页里哪句话要先改？','description':'跨境保健品被媒体点名后，有的店铺停了直播，回头改详情页。先把自己的产品介绍读一遍，分清哪句在讲配料、哪句在承诺效果，再对照包装找依据。','hashtags':['跨境保健品','商品详情页','保健品包装','硬胶囊代工','香港代工']},
 {'source_hash':'8d91b5c1bb2826f2b2753cb6fe24e1de1d1dee7341d94ecda18ef40a437b03e0','title':'缺了产地证明，谁来确认替代文件？','description':'原来的产地证拿不到，换一家机构出证行不行？先问文件由谁签发，再问收件方这票货认不认。要分批交货的，把对方的答复和对应批次记在一起。','hashtags':['产地证明','香港产地来源证','保健食品代工','香港生产','跨境保健食品']},
 {'source_hash':'1ca49cad4e66e6654c036752aadc7bf703fedb0287b0a5efb51a50fca61fd940','title':'同一款硬胶囊换个平台卖，备货前先问哪两件事？','description':'老店卖得好，换个平台不一定能马上开卖。备首批货之前，先问新平台的类目收不收这类硬胶囊，再看上架要交的资料手上齐不齐。','hashtags':['硬胶囊代工','跨境电商','平台上架','保健食品代工','跨境开店']},
]

def examples_for(source_hash):
    return [{k:v for k,v in item.items() if k != 'source_hash'} for item in EXAMPLES if item['source_hash'] != source_hash]

def fingerprint(text):
    payload = {key: text[key] for key in ('title', 'description', 'hashtags')}
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':')).encode('utf8')).hexdigest()


def validate(value, cfg, expected_source=None):
    if not isinstance(value, dict):
        raise ValueError('尚无发布资料')
    title, description, tags = (value.get(k) for k in ('title', 'description', 'hashtags'))
    if (not isinstance(title, str) or not 1 <= len(title.strip()) <= 30
            or '\n' in title or '\r' in title or title[-1] not in '。！？!?'):
        raise ValueError('抖音标题须为 30 字以内、带句末标点的一句话')
    if not isinstance(description, str) or not 40 <= len(description.strip()) <= 90:
        raise ValueError('发布描述须为 40 至 90 字')
    if (not isinstance(tags, list) or not 3 <= len(tags) <= 5
            or any(not isinstance(tag, str) or not tag or re.search(r'[\s#]', tag) for tag in tags)
            or len(set(tags)) != len(tags)):
        raise ValueError('需要 3 至 5 个互不相同且不含空格或 # 的话题')
    if value.get('sha256') != fingerprint(value):
        raise ValueError('发布文字指纹不符，请重新保存')
    if expected_source is not None and value.get('source_script_hash') != expected_source:
        raise ValueError('正文已变化，请重新核对发布文字')
    hits = local_check('\n'.join([title, description, *tags]), cfg['rules'], cfg)
    if hits:
        raise ValueError('发布文字命中合规词或风险：'+ '、'.join(dict.fromkeys(h['quote'] for h in hits)))
    return value


def bind(value, source_hash, cfg, origin):
    result = {**value, 'source_script_hash': source_hash, 'origin': origin, 'policy': POLICY}
    result['sha256'] = fingerprint(result)
    return validate(result, cfg, source_hash)


def approved_title(title):
    if isinstance(title, str):
        return title.strip()
    # Visual title cards may contain literal punctuation or intentional breaks.
    # Treat them as model context, not as an automatically concatenated caption.
    return '\n'.join(str(line).strip() for line in (title or []) if str(line).strip())


def description_sentences(text):
    return [part.strip() for part in re.findall(r'[^。！？!?；;]+[。！？!?；;]?', text) if part.strip()]


def evidence_lines(value, selected, numbered):
    """Keep the cited context grounded when a summary combines related source lines."""
    anchors = []
    if re.search(r'替代(?:文件|证件|材料)', value):
        anchors.append(r'替代|替换|换.{0,15}(?:机构|单位).{0,8}(?:出证|签发)')
    if re.search(r'(?:缺|拿不到|找不到).{0,10}(?:产地|证明|证书|证件|文件)', value):
        anchors.append(r'(?:缺|拿不到|找不到).{0,20}(?:产地|证明|证书|证件|文件)')
    named_batch = re.search(r'(?:一批|某批|这批)([一-鿿]{2,8}?)(?=缺|没有|拿不到)', value)
    if named_batch:
        anchors.append(re.escape(named_batch.group(1)))
    for anchor in anchors:
        if any(re.search(anchor, numbered[line]) for line in selected):
            continue
        exact = next((line for line, text in numbered.items() if re.search(anchor, text)), None)
        if exact is None:
            raise ValueError('口播没有这项说法：' + value)
        if len(selected) == 1 and (len(value) <= 10 or
                all(part not in value for part in ('先问','再问','签发','收件','批次','确认'))):
            selected = [exact]
        else:
            selected = list(dict.fromkeys([*selected, exact]))[-2:]
    # A question can be supported by one line about the decision and a separate
    # line naming the product. Keep both when the title or description names it.
    for form in dict.fromkeys(DOSAGE_FORMS.findall(value)):
        if any(form in numbered[line] for line in selected):
            continue
        exact = next((line for line, text in numbered.items() if form in text), None)
        if exact is None:
            raise ValueError('口播未提到这一剂型：' + form)
        selected.append(exact)
    return sorted(selected)


def should_refresh(value, *, published=False):
    # Only a known automatically generated older version may be replaced.
    if published or not isinstance(value, dict) or value.get('origin') != '自动生成' or value.get('policy') not in (None, '完整口播发布资料-v1', '完整口播发布资料-v2'):
        return False
    try:
        return value.get('sha256') == fingerprint(value)
    except (KeyError, TypeError):
        return False


def create(title, lines, cfg, source_hash, model=None, *, prior_issue=''):
    from model import STRING, arr, obj
    lines = [line.strip() for line in lines if line.strip()]
    narration = '\n'.join(lines)
    if not narration:
        raise ValueError('缺少完整口播')
    existing_title = approved_title(title)
    schema = obj(title=STRING, description=STRING, hashtags=arr(STRING))
    index = {'type':'integer'}
    preserve_title = ('\n' not in existing_title and not crossborder_warnings([existing_title])
                      and not local_check(existing_title, cfg['rules'], cfg)
                      and (0 < len(existing_title) < 30 or len(existing_title) == 30 and existing_title[-1] in '。！？!?'))
    def punctuate(text):
        text = text.strip()
        if text and text[-1] not in '。！？!?':
            text += '？' if re.search(r'吗$|呢$|为何|哪个|哪些|哪句|哪两|哪里|怎么|如何|什么|能不能|是不是|谁来', text) else '。'
        return text
    numbered = dict(enumerate(lines, 1))
    data = json.dumps({'完整口播': narration, '已审批标题（可用时采用）': existing_title if '\n' not in existing_title else ''}, ensure_ascii=False)
    forbidden = sorted({word for category in cfg['rules']['categories'] for word in category['words']})
    prompt = ('为抖音按完整口播写发布资料。标题一句、12至24字并带句末标点，'
              '描述40至90字，两至三句。第一句给出老板眼下遇到的具体情况，后面说清看完能知道该问谁、问什么或核对什么。语言通顺，可不提工厂，不照抄开场。'
              '具体情况如只在口播里作为设问、条件或建议出现，就用问句或条件句写，不能杜撰有一位老板实际发生了什么、还没做什么。不要从工厂名称反推这批货的品类。'
              '话题3至5个，写成老板会搜的完整词组，例如具体产品加代工、证件全称、经营环节或人群。可概括口播已有意思，无需逐字选词。避开孤立的「平台」「批次」「配料」「类目」和生造词。'
              '只使用稿内事实，不能新增数字、功效、承诺和品牌。谁执行、谁决定、谁核对须与原文一致；原文只举例或只提醒有风险时不写成已证实、已违规或必然结果。选用中性表述，所有话题不带#。'
              '正文需要第二次提及同一跨境平台时，可用“目标店铺”“打算在哪儿卖”，不要写成孤立的“平台”或“平台名称”。同样避免在提过跨境产品后再写裸称“产品”。'
              + '\n' + skill_rule() + '\n逐字避开现有词库词条，词条既不能单用也不能作为输出中其他词的一部分：' + json.dumps(forbidden, ensure_ascii=False) + '\n'
              + '以下示范只参考句式，旧用语一律以当前跨境规则为准，事实必须来自本篇口播：' + json.dumps(examples_for(source_hash),ensure_ascii=False) + '\n'
              + ('直接保留审批标题原文。' if preserve_title else '审批标题分行仅供参考，从整篇写成一个完整问题或一句有明确看点的话。若原题首行交代场景、末行问具体问题，请整合为自然的一句。禁止换行或照抄多行标题。') + '\n' + data)
    if re.search(r'缺|拿不到|找不到|没有', narration) and not DEFINITE_SHIPMENT_BLOCK.search(narration):
        prompt += '\n口播提到暂缺材料时，情境句直接说缺了哪份材料。不要推断实际发货、入仓、放行或办证结果。'
    if prior_issue:
        prompt += '\n上次预览的具体问题，这次须避免：'+prior_issue
    own_model = model is None
    model = model or open_writer(cfg)
    reason = ''
    numbers = re.compile(r'\d+(?:[.．]\d+)?%?')
    try:
        for _ in range(2):
            try:
                candidate = model.ask(prompt + ('\n重写原因：' + reason if reason else ''), schema)
                candidate['title'] = punctuate(existing_title if preserve_title else candidate['title'])
                if '\n' in existing_title and existing_title.rstrip().endswith(('？','?')) and not candidate['title'].endswith(('？','?')):
                    raise ValueError('标题只保留了场景，遗漏审批标题里的问题')
                candidate['description'] = re.sub(r'^(?:观众(?:可以|能够|能)了解(?:到)?|通过本视频可以了解)[:：， ]*', '', candidate['description']).strip()
                result = bind(candidate, source_hash, cfg, '自动生成')
                if ISSUER_ACCEPTANCE.search(result['description']) and not ISSUER_ACCEPTANCE.search(narration):
                    raise ValueError('描述把签发方写成认可方，但口播无此依据。分别核对谁签发文件、哪一方确认能否接受。')
                if DEFINITE_SHIPMENT_BLOCK.search(result['description']) and not DEFINITE_SHIPMENT_BLOCK.search(narration):
                    raise ValueError('描述写成货物已确定无法发货或放行，但口播没有这个结论。应讲事实和需要向谁确认。')
                if re.search(r'保证|确保|必定|一定能', result['title'] + result['description']):
                    raise ValueError('请改为提出核对步骤，去掉保证、确保或一定能办成的措辞')
                desc = re.sub(r'[\W_]', '', result['description'])
                raw = re.sub(r'[\W_]', '', narration)
                if len(desc) >= 16 and desc[:16] == raw[:16]:
                    raise ValueError('描述照抄开场')
                generic = [tag for tag in result['hashtags'] if tag in GENERIC_TOPICS]
                if generic:
                    raise ValueError('这些话题太宽泛，请改为可搜索的完整词组：'+'、'.join(generic))
                if any(re.search(r'疗效|治疗|治病', tag) for tag in result['hashtags']):
                    raise ValueError('话题改为中性的产品、配料或生产环节，避免把风险提示写成作用宣称')
                extra_numbers = set(numbers.findall(' '.join([result['title'], result['description'], *result['hashtags']]))) - set(numbers.findall(narration))
                if extra_numbers:
                    raise ValueError('发布资料出现原口播没有的数字')
                sentences = description_sentences(result['description'])
                if not 2 <= len(sentences) <= 3 or any(sentence[-1] not in '。！？!?' for sentence in sentences):
                    raise ValueError('描述须为两至三个完整句子')
                if re.search(r'了解更多|欢迎咨询|本视频|带你了解|干货分享|值得关注|详情请看', result['description']):
                    raise ValueError('描述含空泛套话')
                issues = crossborder_warnings([result['title'], result['description'], *result['hashtags']])
                if issues:
                    raise ValueError('未按 skill 使用跨境用语：' + '；'.join(f'{quote}〔{terms}〕' for quote, terms in issues))
                keys = ['title'] + [f'd{i}' for i in range(1,len(sentences)+1)] + [f't{i}' for i in range(1,len(result['hashtags'])+1)]
                values = [result['title'], *sentences, *result['hashtags']]
                citation_schema = obj(**{key:arr(index) for key in keys})
                review = model.ask(
                    '逐项选择能完整支持该项含义的口播行号，每项返回一行或两行整数编号。'
                    '如果一项既点名剂型，又描述核对动作，可分别引用说明剂型和说明动作的行。'
                    '别仅按相同词匹配。t 开头的项是搜索话题，选择能证明该对象或环节确实讲到了的行。不得编造行号。\n'
                    + json.dumps({'口播':numbered,'逐项':dict(zip(keys,values))},ensure_ascii=False), citation_schema)
                evidence = {}
                for key, value in zip(keys, values):
                    lines_ref = review.get(key)
                    if (not isinstance(lines_ref,list) or not 1 <= len(lines_ref) <= 2
                            or len(set(lines_ref)) != len(lines_ref)
                            or any(type(n) is not int or n not in numbered for n in lines_ref)):
                        raise ValueError(f'{key} 的口播依据行号无效')
                    lines_ref = evidence_lines(value, lines_ref, numbered)
                    evidence[key] = {'text':value,'lines':lines_ref,'source':[numbered[n] for n in lines_ref]}
                verdict_schema = obj(**{key:obj(supported={'type':'boolean'},readable={'type':'boolean'},reason=STRING) for key in keys})
                verification = model.ask(
                    '独立逐项复核。title 和 d 开头的项是完整句子，检查引用是否支持该句的事实与主体，句子是否通顺。'
                    't 开头的是搜索话题，要求引用确实讲到该产品、证件、环节或人群，话题不用复述全篇观点。'
                    '当前规则要求把涉及产品、品牌、平台和电商的用语写成跨境用语。把旧口播的“平台”规范成“跨境平台”等，可以视为用语规范。不能新增具体销售地、产品品类或事实结果。'
                    '逐句区分动作、角色、证据、前提与结果；例如由谁签发和由谁认可属于不同动作，媒体点名和认定违规属于不同结论。'
                    '原文问能否、只谈风险或建议核对时，候选不能增加确定的结果或服务。合理改述可以通过。'
                    '每项给 supported、readable 和简短 reason。\n'
                    + json.dumps(evidence,ensure_ascii=False), verdict_schema)
                for key in keys:
                    verdict = verification.get(key) or {}
                    if verdict.get('supported') is not True or verdict.get('readable') is not True:
                        raise ValueError(f'{key} 引用复核未通过：{verdict.get("reason", "缺少判断")}')
                    evidence[key]['review'] = verdict
                result['evidence'] = evidence
                result['writing_model'] = dict(getattr(model, 'metadata', {}) or {}) if isinstance(getattr(model, 'metadata', None), dict) else {}
                return result
            except (ValueError, TypeError, KeyError) as error:
                reason = str(error)
        raise ValueError('发布资料待处理，按口播重写一次仍未通过：' + reason)
    finally:
        if own_model:
            model.close()


def for_variant(variant, cfg, model=None):
    from v2_batches import script_hash
    source_hash = script_hash(variant)
    pending = variant.get('publish_text_pending') or {}
    issue = str(pending.get('error','')) if pending.get('source_script_hash') == source_hash else ''
    return create(variant.get('title_lines'), variant.get('lines', []), cfg, source_hash, model, prior_issue=issue)


def edit(variant, cfg, title, description, hashtags):
    from v2_batches import script_hash
    return manual(title, description, hashtags, cfg, script_hash(variant))


def manual(title, description, hashtags, cfg, source_hash):
    value = {'title': str(title).strip(), 'description': str(description).strip(),
             'hashtags': [str(tag).strip().lstrip('#') for tag in hashtags]}
    result = bind(value, source_hash, cfg, MANUAL)
    result['wording_warnings'] = [f'{quote}〔建议核对跨境用语：{terms}〕' for quote, terms in
                                 crossborder_warnings([value['title'], value['description'], *value['hashtags']])]
    return result


def article_lines(script):
    text = str(script).strip()
    headings = list(re.finditer(r'(?m)^#{1,3}\s+.*$', text))
    if headings:
        spoken = next((heading for heading in headings if '口播稿' in heading.group()), None)
        if not spoken:
            raise ValueError('文档未标出口播稿段落')
        end = next((heading.start() for heading in headings if heading.start() > spoken.start()), len(text))
        text = text[spoken.end():end].strip()
    if not text:
        raise ValueError('科普口播稿段落为空')
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines, hashlib.sha256('\n'.join(lines).encode('utf8')).hexdigest()


def from_article(script, cfg, title=None, model=None):
    lines, source_hash = article_lines(script)
    return create(title, lines, cfg, source_hash, model)


def unattended(generator, *args, **kwargs):
    # The native inbox reads a single JSON response, while the model reports progress.
    with redirect_stdout(sys.stderr):
        return generator(*args, **kwargs)


def limit_title(title, max_characters):
    if not isinstance(max_characters, int) or max_characters < 1:
        raise ValueError('标题长度上限无效')
    return title[:max_characters].rstrip()
