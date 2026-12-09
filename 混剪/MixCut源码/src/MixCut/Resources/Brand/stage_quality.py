"""Checks of finished narration across sibling scripts and stage fact boundaries.

These conservative checks report wording for the model/editor to revise; passing is
not evidence of legal compliance. Only the explicitly supplied company quotation is
exempted from comparisons.
"""
import re
from difflib import SequenceMatcher


def _compact(text):
    return re.sub(r'[^\w\u3400-\u9fff]+', '', str(text or ''), flags=re.UNICODE).lower()


def _body(variant):
    lines = variant.get('lines') or []
    if isinstance(lines, str):
        return lines
    return '\n'.join(str(line) for line in lines)


def _title(variant):
    value = variant.get('title_lines') or variant.get('title') or []
    return value if isinstance(value, str) else ''.join(str(line) for line in value)


def _without_quote(text, quote):
    # Both narration and approved ending may be split into different subtitle lines.
    body, approved = _compact(text), _compact(quote)
    if approved:
        body = body.replace(approved, '')
        # Approved sentences can occur independently, in a different order.
        for sentence in re.split(r'[。！？!?；;\n]+', str(quote)):
            part = _compact(sentence)
            if len(part) >= 12:
                body = body.replace(part, '')
        # Partial verbatim portions of the approved quotation are also allowed.
        # Only remove literal contiguous spans of that quotation.
        while True:
            block = SequenceMatcher(None, body, approved, autojunk=False).find_longest_match()
            if block.size < 12:
                break
            body = body[:block.a] + body[block.a + block.size:]
    return body


def _sentences(text, quote):
    approved = _compact(quote)
    return [part for part in (_compact(s) for s in re.split(r'[。！？!?；;\n]+', text))
            if len(part) >= 12 and (not approved or part not in approved)]


def _opening(text):
    return _compact(re.split(r'[。！？!?；;\n]+', text.strip(), maxsplit=1)[0])


def _affirmed(sentence, pattern):
    """Match affirmative claims while allowing a nearby explicit negation."""
    for match in re.finditer(pattern, sentence):
        prefix = sentence[max(0, match.start() - 7):match.start()]
        if not re.search(r'(?:不|并非|不是|不能|未必|无须|无需)[^，,。！？!?；;]{0,5}$', prefix):
            return True
    return False


def body_issues(variant, siblings, stage, company_quote=''):
    """Return actionable issues for this variant against other finished siblings.

    variant/siblings contain title_lines and lines (strings or lists). Pass only the
    exact, approved company ending in company_quote, not the whole stage guidance.
    The caller should exclude the current variant from siblings.
    """
    issues = []
    # Only the exact newly authorized service sentences are exempted; all other
    # wording remains subject to the existing sibling comparison.
    if stage == 'bonded':
        from stages import BONDED_ALTERNATIVE
        allowed_sentences = [x for x in re.split(r'[。！？!?；;\n]+', BONDED_ALTERNATIVE) if x]
    else:
        allowed_sentences = []
    def remove_exact_allowed(value):
        for sentence in allowed_sentences:
            value = value.replace(sentence, '')
        return value
    text = remove_exact_allowed(_body(variant))
    clean = _without_quote(text, company_quote)
    title, opening = _compact(_title(variant)), _opening(text)
    sentences = _sentences(text, company_quote)
    for sibling in siblings or []:
        other = remove_exact_allowed(_body(sibling))
        other_clean = _without_quote(other, company_quote)
        other_title, other_opening = _compact(_title(sibling)), _opening(other)
        if title and title == other_title:
            issues.append('标题与同组稿件重复，请更换标题和切入点。')
        if len(opening) >= 10 and len(other_opening) >= 10 and SequenceMatcher(None, opening, other_opening, autojunk=False).ratio() >= .88:
            issues.append('实际口播开头与同组稿件重复，请改写开场。')
        other_sentences = _sentences(other, company_quote)
        if set(sentences).intersection(other_sentences):
            issues.append('正文与同组稿件复用了整句，请重新表达具体判断和动作。')
        if clean and other_clean:
            matcher = SequenceMatcher(None, clean, other_clean, autojunk=False)
            block = matcher.find_longest_match()
            if block.size >= 18:
                issues.append('正文与同组稿件存在连续重复片段「' + clean[block.a:block.a + min(block.size, 60)] + '」，请换角度和表达，不要只调整断句。')
            if min(len(clean), len(other_clean)) >= 40 and matcher.ratio() >= .72:
                issues.append('正文主体与同组稿件过于相近，请更换具体对象、判断顺序和情境。')
    if stage in ('ingredient', 'certificate'):
        for sentence in re.split(r'[。！？!?；;\n]+', text):
            if not sentence.strip():
                continue
            tentative = bool(re.search(r'可能|或许|也许|有时|不一定|未必|风险', sentence))
            if _affirmed(sentence, r'(?:确保|保证|包|百分之百|一定能|必定能).{0,10}(?:合规)?(?:通关|入关|清关|放行|过关)'):
                issues.append('不能保证合规通关或放行；请按具体产品和订单核对。')
            if not tentative and _affirmed(sentence, r'(?:钱|资金|货物|货).{0,12}(?:全损|全部损失|打水漂|血本无归)'):
                issues.append('不要将钱货损失写成必然结果，应说明可能的风险。')
            if stage == 'certificate':
                if _affirmed(sentence, r'(?:唯一|唯一的|惟一)(?:可食用)?依据'):
                    issues.append('不要把某张证书说成唯一依据，应按订单核对是否需要。')
                if not tentative and _affirmed(sentence, r'(?:缺|没有|没办|未办|否则).{0,20}(?:必然|一定|直接|必定|就会|就要).{0,8}(?:扣货|拦截|扣下|卡住|退运)'):
                    issues.append('不要断言缺少证书必然扣货或拦截，应按具体订单核对。')
                if not tentative and _affirmed(sentence, r'(?:同行|别人|对方).{0,12}(?:因为|凭|靠|正是).{0,15}(?:证书|证件|证).{0,12}(?:才|就|能够|能).{0,6}(?:通关|入关|放行|过关)'):
                    issues.append('没有证据时不要替同行通关结果归因，应核对本单资料。')
    if stage == 'label':
        for sentence in re.split(r'[。！？!?；;\n]+', text):
            if not sentence.strip():
                continue
            # A quoted example paired with a definite jurisdiction verdict needs
            # evidence; ordinary examples and requests to check remain acceptable.
            quoted = re.search(r'[“‘「『][^”’」』]{1,40}[”’」』]', sentence)
            locale = re.search(r'某国|目标国|目标市场|国内|境外|海外|产地|销售地|进口国|当地', sentence)
            verdict = re.search(r'禁用|禁止|不被允许|不允许|违法|违规|允许|合法|可以(?:使用|印|写|宣称)', sentence)
            tentative = re.search(r'可能|也许|或许|不一定|是否|能否|需(?:要)?(?:先)?核对|查清|确认|要核实', sentence)
            if quoted and locale and verdict and not tentative:
                issues.append('具体标签措辞在某地是否允许须有依据；可要求核对，不要直接判定合法或禁止。')
            if re.search(r'(?:确保|保证|百分之百|完全)(?:每.{0,5}|所有|全部|任何|其)?(?:句|条|项|个)?(?:文案|标签|表述|文字)?.{0,6}(?:合规|合法|通过|无违规)', sentence):
                issues.append('标签审核不能承诺全部合规或保证通过，应说明生产前核对和复审。')
            if re.search(r'(?:绝不|一律不|禁止|不得|不能).{0,8}(?:允许)?(?:再)?(?:修改|改动|更改)', sentence) and re.search(r'原料|备料|生产|定稿', sentence):
                issues.append('不要声称备料或生产前后一律不允许改标签；应在生产前安排审核。')
    if stage == 'bonded':
        if re.search(r'(?:成分|配方).{0,6}合规(?:性)?(?:建议|审核|评估)', text):
            issues.append('不要将入仓建议扩大为成分或配方合规建议、审核或评估。')
        for clause in re.split(r'[，,。！？!?；;\n—]+', text):
            for region in ('华南', '华东'):
                # Area-wide entry verdicts need a particular, unnamed example warehouse.
                region_claim = re.search(region + r'[^，,。！？!?；;\n]{0,14}?(?:不能|不可以|不允许|能|可以|允许|可)[^，,。！？!?；;\n]{0,4}(?:进|入)', clause)
                if region_claim and not re.search(region + r'(?:地区)?(?:的)?(?:某|有的|部分|个别|一些|一个|这个|那个|不同的).{0,8}仓', clause):
                    issues.append('华南、华东的入仓差异只能举某个具体但不点名的仓为例，不要概括整个地区。')
        for sentence in re.split(r'[。！？!?；;\n]+', text):
            if not sentence.strip():
                continue
            uncertain = re.search(r'可能|也许|或许|风险|不一定|未必|有时|有可能', sentence)
            if re.search(r'(?:仓|仓方|入仓).{0,12}(?:政策|规定).{0,4}(?:变了|改变了|调整了)', sentence) and not uncertain:
                issues.append('没有依据不要断定仓方政策已经变化；说明不同仓的政策可能不同并核对目标仓。')
            # A later tentative clause does not qualify an earlier definite loss.
            for clause in re.split(r'[，,：:—–；;]', sentence):
                if re.search(r'(?:钱|资金|货|库存|整批|这一批).{0,12}(?:打水漂|全部损失|全亏|全部亏损|血本无归)', clause) and not re.search(r'可能|也许|或许|风险|不一定|未必|有时|有可能', clause):
                    issues.append('不要把钱货损失写成必然结果；说明可能的风险及具体应对。')
            if re.search(r'(?:一.{0,10}(?:入仓|进仓).{0,4}就.{0,6}(?:卡|拦)|(?:政策|仓区).{0,8}直接决定.{0,8}(?:入仓|进仓|能否))', sentence) and not uncertain:
                issues.append('不要把入仓结果归结为必然；按具体仓和成分核对政策。')
    return list(dict.fromkeys(issues))
