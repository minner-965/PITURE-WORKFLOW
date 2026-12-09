import re

BRAND = '香港万物荟保健食品工厂'


def is_factory_brand(cfg):
    name = str((cfg or {}).get('brand', {}).get('name', ''))
    return '万物荟' in name or '萬物薈' in name


def ending_route(text):
    """Classify the actual topic, never metadata such as source or path."""
    text = str(text or '')
    # Specific signals outweigh generic words such as 配方, 生产 and 打样.
    hygiene = len(re.findall(r'卫生|微生物|菌落|致病菌|车间清洁|消毒|污染|证书|证明|资质|产地来源|原产地|自由销售|单据|食环', text))
    risk = len(re.findall(r'风险成分|违禁成分|禁用成分|敏感成分|成分风险|配方风险|成分合规|原料.{0,10}(?:可用|能用|合规|禁用|限制)|(?:核对|核查|检查|排查|查).{0,8}(?:原料|成分)', text))
    oem = len(re.findall(r'代工|打样|样品|包装|生产|出货|剂型|配方|条包|封口|封边|混料|混合机|配料', text))
    # Packaging-specific visual cues can identify an OEM topic even when a
    # draft does not repeat the generic word 包装. Standalone 实样 or 3D is
    # insufficient because those words also occur in unrelated subjects.
    packaging_structure = bool(re.search(r'(?:盒子|纸盒|盒型|盒盖|盒体).{0,8}(?:结构|开合|分格)|(?:结构|开合|分格).{0,8}(?:盒子|纸盒|盒型|盒盖|盒体)', text, re.I))
    if hygiene and hygiene >= risk:
        return 'hygiene'
    if risk:
        return 'risk'
    if oem or packaging_structure:
        return 'oem'
    return 'risk' 


def default_ending(route):
    return {
        'risk': '香港万物荟保健食品工厂熟悉各类风险成分，可以帮老板在打样前核对配方，规避用料风险。',
        'hygiene': '香港万物荟保健食品工厂有合法生产资质，可协助办理产品检查证书和香港产地来源证。',
        'oem': '香港万物荟保健食品工厂提供香港全流程代工，可对接配方、打样、生产及包装。',
    }[route]


def valid_ending(text, route):
    """Require affirmative company claims; questions and negative contrasts do not count."""
    clauses = re.split(r'(?<=[。！？!?；;])', str(text or ''))
    positive = []
    for clause in clauses:
        if re.search(r'[？?]|是否|能否|可否|是不是|难道|不(?:是|能|会|提供|负责|熟悉|协助|办理|具备|具有|拥有)|并非|不是|没有|未有|并未|无法|不能|不会|无能力|无需|无须', clause):
            continue
        positive.append(clause)
    joined = ''.join(positive)
    # Anchor the action to our explicit company, not another factory or client.
    brand = r'(?:香港万物荟保健食品工厂|我们(?:香港)?(?:万物荟)?(?:保健食品)?工厂)'
    match = re.search(brand, joined)
    if not match:
        return False
    tail = joined[match.start():]
    if re.search(r'(?:其他工厂|别家|对方|客户|品牌方|第三方|供应商|监管部门)', tail):
        return False
    if route == 'risk':
        return bool(re.search(r'(?:打样前|提前)', tail) and re.search(r'熟悉[^。！？；;]{0,12}风险成分', tail) and re.search(r'(?:帮|协助)[^。！？；;]{0,15}(?:核对|识别|排查)', tail) and re.search(r'规避[^。！？；;]{0,5}风险', tail))
    if route == 'hygiene':
        return bool(re.search(r'合法[^。！？；;]{0,8}(?:生产)?资质', tail) and re.search(r'(?:协助|帮助)[^。！？；;]{0,6}办理[^。！？；;]{0,12}产品检查证书', tail) and re.search(r'(?:香港产地来源证|原产地证)', tail))
    if route == 'oem':
        return bool(re.search(r'香港全流程代工', tail) and re.search(r'配方|打样|生产|包装', tail))
    return False
