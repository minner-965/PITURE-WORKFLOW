"""Company sources and buyer-facing copy for the series beginning with film 026."""
import hashlib
import json
import re
from unicodedata import normalize
from pathlib import Path

from material import scope, series_rules

WRITING_RULES = series_rules['文案']['科普新稿']
SKILL = scope.parents[3] / WRITING_RULES['跨境用语来源']
VERSION = '万物荟科普口播-v1'
WRITING_VERSION = WRITING_RULES['版本']
MIX_PROFILE = series_rules['声音']['混音版本']
FIRST = {'检验检疫与跨境电商': 21, '跨境白皮书': 9}
HOOKS = ('人群点名型','痛点提问型','结果前置型','反常识型','对比选择型','避坑提醒型',
         '悬念留白型','数字清单型','场景代入型','故事转折型','实物证据型')
FACTS = {
    'risk_ending': '香港万物荟保健食品工厂熟悉各类风险成分，可以帮老板在打样前核对配方，规避用料风险。',
    'hygiene_ending': '香港万物荟保健食品工厂有合法生产资质，可协助办理产品检查证书和香港产地来源证。',
    'oem_ending': '香港万物荟保健食品工厂提供香港全流程代工，可对接配方、打样、生产及包装。',
    'dosage': '能做片剂、软胶囊、硬胶囊和粉剂（包括独立粉剂条包）。',
    'sample_label': '服务覆盖配方沟通、工艺确认、打样、包装方案、标签核对、采购、生产包装、办证和出货。',
    'factory': '工厂在香港承接跨境保健食品OEM/ODM。',
    'own_brand': '选用成熟配方，做自己的品牌',
    'custom': '只有客户有自己的配方、样品或规格要求时才说“按要求做配方定制”。',
    'origin': '用于这批货向内地进口申报时证明香港原产地。',
    'local_sale': '用于证明证书所列产品可在香港自由销售。',
    'inspection': '由香港食物环境卫生署（食环署）出具，对应具体食品批次。',
}
PRODUCT_TERMS = ('瓶装硬胶囊','瓶装软胶囊','独立粉剂条包','粉剂条包','条包粉剂','独立条包',
                 '袋装粉剂','瓶装片剂','硬胶囊','软胶囊','片剂','粉剂','条包')
BRAND_RULE = series_rules['文案']['品牌呈现']


def company_only(account, number):
    first = BRAND_RULE['分账号起始序号'].get(account)
    return first is not None and number is not None and int(number)>=first


def check_public_text(plan, text):
    policy=plan.get('publicBrand')
    if policy is None:
        if company_only(plan.get('account'),plan.get('number')):
            raise ValueError('本集须按单品牌规则提炼原文')
        return
    if policy.get('policy')!=BRAND_RULE['版本']:
        raise ValueError('本集使用的品牌呈现规则已过期')
    def normalized(value):
        return ''.join(c for c in normalize('NFKC',value).casefold() if c.isalnum())
    public=normalized(text)
    for name in policy['excludedNames']:
        term=normalized(name)
        if term and term in public:
            raise ValueError('对外内容出现第三方品牌或商品名：'+name)


def reviewed_keys(plan, tags, field):
    from material import read
    index=read(scope/'素材索引/library.json')
    reviewed={k:v.get('brandSource',{}) for k,v in tags.items()
              if v.get('brandUse') in ('通用无品牌','万物荟自有')}
    reviewed.update(plan['publicBrand'].get(field,{}))
    return {k for k,stamp in reviewed.items() if k in index
            and all(stamp.get(key)==index[k][key] for key in ('size','mtime'))}


def spoken_product(voice):
    for term in PRODUCT_TERMS:
        if term in voice:
            return term
    raise ValueError('工厂口播请直接说出与文章有关的产品形态，例如硬胶囊、软胶囊、片剂或粉剂。')


def applies(account, row):
    return account in FIRST and int(row['序号']) >= FIRST[account]


def fingerprint(plan):
    parts=[plan['title'],plan['editorialBrief'],plan['scenes']]
    if plan.get('publicBrand'):
        parts.extend((plan['publicBrand'],plan.get('portraitLayout')))
    for field in ('retentionBrief','packComparison','documentDesk','packingBench','specimenAtlas','dispatchBoard'):
        if field in plan:parts.append(plan[field])
    return hashlib.sha256(json.dumps(parts,
                                     ensure_ascii=False,sort_keys=True).encode()).hexdigest()


def current(ep, proof):
    from material import read
    from speech_pauses import rule_for
    path=ep/'plan.json'
    if not path.is_file():
        return True
    plan=read(path)
    if not applies(plan['account'],{'序号':plan['number']}):
        return True
    template_rule=series_rules['成片']['视觉模板']
    if ((proof.get('edition') or {}).get('seriesNumber',0)>=template_rule['生效总集数']
            and proof.get('visualTemplate',{}).get('version')!=template_rule['版本']):
        return False
    if (plan.get('dispatchBoard') and proof.get('flapReveal',{}).get('version')
            !=series_rules['成片']['翻牌显字']['版本']):
        return False
    if company_only(plan['account'],plan['number']) and proof.get('publicBrandPolicy')!=BRAND_RULE['版本']:
        return False
    pacing=rule_for(plan)
    if pacing and proof.get('speechPauses',{}).get('settings')!=pacing:
        return False
    retention=retention_rule(plan['account'],plan['number'])
    if retention and proof.get('retention',{}).get('version')!=retention['版本']:
        return False
    lead=lead_rule(plan['account'],plan['number'])
    if lead:
        if proof.get('b2bLead',{}).get('version')!=lead['版本']:
            return False
        if proof.get('retention',{}).get('hookEndSeconds',float('inf'))>series_rules['成片']['开头秒']:
            return False
    spec=ep/'实拍选段.json'
    if spec.is_file() and proof.get('footageSelectionSHA256')!=hashlib.sha256(spec.read_bytes()).hexdigest():
        return False
    return (plan.get('editorialBrief',{}).get('version')==VERSION and proof.get('copyFingerprint')==fingerprint(plan)
            and (proof.get('mixProfile')==MIX_PROFILE or (proof.get('video') and proof.get('size'))))


def crossborder_rule():
    lines = SKILL.read_text('utf-8-sig').splitlines()
    start = next((i for i,line in enumerate(lines) if line.startswith('- **跨境用语')), None)
    if start is None:
        raise ValueError('科普写稿缺少文案 skill 的「跨境用语」条款')
    stop = next((i for i in range(start+1,len(lines)) if lines[i].startswith('- ')),len(lines))
    return '\n'.join(lines[start:stop])


def guidance():
    return '\n'.join(WRITING_RULES[key] for key in ('身份','正文顺序','未知事实','公司收尾'))+'\n'+crossborder_rule()


def validate_new_copy(plan):
    """Apply only to newly written scripts, leaving historical film checks intact."""
    from crossborder import warnings
    spoken = [scene['voice'] for scene in plan['scenes']]
    for line in spoken:
        if re.search(r'(?:我|我们)(?:写这篇|写这条|撰写|采访|亲历|实地走访)|(?:厂家|厂商|供应商)(?:曾)?(?:跟我|对我|告诉我)',line):
            raise ValueError('科普口播不能借用原文作者的第一人称经历：'+line)
    issues = warnings([plan['title'],*spoken])
    if issues:
        sentence, terms = issues[0]
        raise ValueError(f'科普片名或口播缺少跨境用语「{terms}」：{sentence}')


def retention_rule(account,number):
    rule=series_rules['文案'].get('留人与引流',{})
    first=rule.get('分账号起始序号',{}).get(account)
    return rule if first is not None and number is not None and number>=first else None


def lead_rule(account,number):
    rule=series_rules['文案']['商家获客']
    first=rule['分账号起始序号'].get(account)
    return rule if first is not None and number is not None and number>=first else None


def verify_lead(brief,closing,rule):
    if brief.get('leadVersion')!=rule['版本'] or not re.search(r'品牌|商家|采购|渠道|经销|分销|企业|买手|供应链',brief['audience']):
        raise ValueError('请选定具体合作商家及其项目，以代工厂身份编稿。')
    if not re.search(r'我们|我厂|万物荟|工厂|私信|来厂',closing):
        raise ValueError('片尾要让商家明白如何就本篇的具体项目与工厂对接。')
    for field in ('leadInput','leadNextStep'):
        phrase=public_words(brief.get(field,''))
        if len(phrase)<2 or phrase not in public_words(closing):
            raise ValueError('请从片尾口播原句中标出商家能带来的资料和工厂可跟进的一步。')
    return dict(version=rule['版本'],audience=brief['audience'],input=brief['leadInput'],nextStep=brief['leadNextStep'])


def public_words(text):
    return ''.join(ch for ch in normalize('NFKC',text) if ch.isalnum())


def verify_retention(plan,timing,page):
    from html import unescape
    rule=retention_rule(plan['account'],plan['number'])
    notes=plan.get('retentionBrief',{})
    first,second,*_=plan['scenes']
    opening=re.search(r'<section\b[^>]*\bid="shot0"[^>]*>(.*?)</section>',page,re.S)
    visible=public_words(unescape(re.sub(r'<[^>]+>','',opening[1]))) if opening else ''
    candidates=[notes['firstFrame']] if notes.get('firstFrame') else [first[k] for k in ('head','voice','focus','note')]
    screen=next((item for item in candidates if public_words(item) and public_words(item) in visible),None)
    if not screen or public_words(notes.get('firstFrameContext','')) not in visible:
        raise ValueError('首镜缺少可读的看点或它适用的对象。请核对实际画面标题。')
    spoken=timing['scenes'][1]['captions'][0]
    quick=notes.get('nextBeat') or spoken['text']
    if notes.get('nextBeat') and (not public_words(spoken['text']).startswith(public_words(quick)) or not public_words(second['voice']).startswith(public_words(quick))):
        raise ValueError('第二个语段开头须兑现分镜中选定的第一条线索。')
    closing=notes.get('closingAction') or plan['scenes'][-1]['voice']
    if public_words(closing) not in public_words(timing['scenes'][-1]['spoken']):
        raise ValueError('请把片尾约定的实际动作放进口播。')
    return dict(version=rule['版本'],firstFrame=screen,firstPayoff=quick,firstPayoffSeconds=round(spoken['start'],3),
                hookEndSeconds=round(timing['scenes'][0]['voiceEnd'],3),closingAction=closing)


def validate(plan):
    brief = plan['editorialBrief']
    lead=lead_rule(plan.get('account'),plan.get('number'))
    if lead:
        verify_lead(brief,plan['scenes'][-1]['voice'],lead)
    if brief.get('version') != VERSION:
        raise ValueError('缺少当前科普文案规则')
    for field in ('product','audience','decision','articleSummary','originalAngle','reason'):
        if not str(brief.get(field, '')).strip():
            raise ValueError('缺少编稿信息 ' + field)
    if any(brief.get(k) not in HOOKS for k in ('hook','originalHook')):
        raise ValueError('请选择附件中的钩子类型')
    selected = brief.get('companyFacts', [])
    if not 1 <= len(set(selected)) == len(selected) <= 3 or not set(selected) <= FACTS.keys():
        raise ValueError('本条需要一至三项附件中的工厂事实')
    scenes = plan['scenes']
    if retention_rule(plan.get('account'),plan.get('number')):
        opening=public_words(scenes[0]['voice'])
        if opening in ('你知道吗','发生了什么','今天聊点什么','猜猜是什么','开春直播间在推什么'):
            raise ValueError('第一句过于宽泛，请点明原文里的反差、实物细节或商家正要做的项目决定。')
        lead=re.split(r'[，。！？、：]',scenes[1]['voice'].strip(),maxsplit=1)[0]
        if re.fullmatch(r'(?:[二〇零一三四五六七八九]{4}|20\d\d)年(?:开春|初|末|春天)?|开春以来|根据这篇文章|我们先来看背景|接下来一起看看',lead):
            raise ValueError('先承接开头的问题，再交代日期或背景。')
    applications = [s for s in scenes if s.get('evidenceKind') in ('company','application')]
    if not any(s.get('evidenceKind') == 'company' for s in applications):
        raise ValueError('缺少与原文有联系的公司产品说明')
    if any(not set(s.get('companyFacts', [])) <= set(selected) for s in applications):
        raise ValueError('工厂说明超出本条选择的依据')
    public = plan['title'] + ''.join(s[k] for s in scenes for k in ('voice','head','focus','note'))
    public_brief=' '.join(brief[k] for k in ('articleSummary','originalAngle','reason'))
    check_public_text(plan,public+' '+public_brief+' '+json.dumps(plan.get('portraitLayout',[]),ensure_ascii=False))
    spoken = ''.join(s['voice'] for s in scenes)
    bridge = ''.join(s['voice'] for s in applications)
    if (spoken.count('万物荟')>2 or ('万物荟' in spoken and '万物荟' not in bridge)
            or not any(word in bridge for word in ('万物荟','我们','我们厂')) or brief['product'] not in bridge):
        raise ValueError('点明本条产品和工厂分工，品牌名只在工厂实际介入时提及一次即可')
    if re.search(r'贴牌|欢迎咨询|包过|保证通关|保证清关|保证见效|独家研发|原文发表于', public):
        raise ValueError('对外文案含不合适的承诺、用语或角标')
    for scene in scenes:
        if scene.get('evidenceKind','article') == 'article' and '我们' in scene['voice']:
            raise ValueError('公众号原作者与工厂的第一人称需要分清')


def publish_script(ep, plan, movie, duration):
    validate(plan)
    brief = plan['editorialBrief']
    sections = ['# ' + plan['title'], '## 原文要点', brief['articleSummary'], '## 钩子判断',
                '原文钩子　' + brief['originalHook'] + '。' + brief['originalAngle'],
                '改稿钩子　' + brief['hook'] + '。' + plan['scenes'][0]['voice'],
                '选择理由　' + brief['reason'], f'## 可直接拍的口播稿｜成片 {duration:.1f} 秒',
                *(s['voice'] for s in plan['scenes'])]
    check_public_text(plan,'\n'.join(sections))
    title='公众号原文' if plan.get('publicBrand') else plan['originalTitle']
    sections.extend(['## 来源','[' + title + '](' + plan['original'] + ')'])
    if not plan.get('publicBrand'):
        for title, url in plan.get('verificationSources', {}).items():
            sections.append(f'[{title}]({url})')
    dest = movie.with_name(movie.stem + '-口播稿.md')
    pending = dest.with_suffix('.tmp')
    pending.write_text('\n\n'.join(sections) + '\n', 'utf-8-sig')
    pending.replace(dest)
    return dest


if __name__ == '__main__':
    import sys
    from material import read
    ep = Path(sys.argv[1])
    if sys.argv[2:]==['--current']:
        print('current' if current(ep,read(ep/'verified.json')) else 'outdated')
        sys.exit(0)
    if not (ep/'plan.json').is_file():
        sys.exit(0)
    plan = read(ep/'plan.json')
    if applies(plan['account'], {'序号':plan['number']}):
        proof = read(ep/'verified.json')
        movie = Path(read(ep/'delivery.json')['file'])
        if movie.stat().st_size != proof['size']:
            raise ValueError('成片和这次文案的验收记录不符')
        print(publish_script(ep, plan, movie, proof['duration']))
