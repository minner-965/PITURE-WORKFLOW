"""Check explicit cross-border wording in new publication copy and narration."""
import re


FIXED_NAMES = re.compile(r'产品检查证书|自由销售证|香港原产地证|香港产地来源证|香港万物荟保健食品工厂')
TERMS = re.compile(r'跨境(?:电商平台|平台规则|平台|电商|保健食品|保健品|产品|品牌|软胶囊|硬胶囊|胶囊|粉剂|片剂)|平台规则|平台|电商|保健食品|保健品|产品|自有品牌|自己的品牌|品牌|软胶囊|硬胶囊|胶囊|粉剂|片剂')


def warnings(fields):
    issues = []
    for field in fields:
        for sentence in re.split(r'[。！？!?；;\n]', field):
            # An established cross-border setting may be referred to as 这款 or 这批货.
            content = FIXED_NAMES.sub('', sentence)
            terms = [m.group() for m in TERMS.finditer(content) if not m.group().startswith('跨境')]
            if terms:
                issues.append((sentence, '、'.join(dict.fromkeys(terms))))
    return issues


def skill_rule():
    from stages import skill_text
    lines = skill_text().splitlines()
    start = next((i for i, line in enumerate(lines) if line.startswith('- **跨境用语')), None)
    if start is None:
        raise ValueError('文案 skill 缺少「跨境用语」规则')
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith('- ')), len(lines))
    return '\n'.join(lines[start:end])
