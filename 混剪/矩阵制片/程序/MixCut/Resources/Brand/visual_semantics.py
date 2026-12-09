"""Conservative affirmative terms from observed descriptions."""
import re

UNCERTAIN=('没有','未见','没看','未看','未能','看不清','无法','不能','不确定','不清楚','未明确','难以','难判断','不易判断','似乎','疑似','可能','或者','或许','类似','看起来','用于','如软胶囊','例如','例如：','比如','制药','药品','医药','字幕','文字','字样','标识','显示数字')
FORMS=('软胶囊','硬胶囊','胶囊','片剂','粉剂','粉料','条包')
STAGES=('称量','分料','混料','加料','取样','检验','巡检','灌装','压片','封口','出料','贴标','清洁','更衣','洗手')
OBJECTS=('软胶囊','硬胶囊','胶囊','片剂','粉剂','粉料','条包','机器','设备','料槽','容器','水槽','洗手池','生产线','瓶','人员','工人','工作人员','人','车间','工厂','实验室','检测','包装','电子秤','原料','粉末','颗粒','裸片','仪器','窗','管道','纸箱','塑料袋','样品','工作台','消毒室','防护服','流水线')

def positive_clauses(text):
    value=re.sub(r'（[^（）]*）|\([^()]*\)', '', str(text or ''))
    clauses=re.split(r'[，,。；;！？!?\n：:]',value)
    return [c.strip() for c in clauses if c.strip() and not c.strip().startswith(('如','例如','比如'))
            and not any(word in c for word in UNCERTAIN)]

def extract(text):
    positive='；'.join(positive_clauses(text))
    stages=[x for x in STAGES if x in positive]
    for stage, terms in {'称量':('电子秤','秤显','称重','秤上'), '研发/实验':('研发人员','实验台','小试','实验室'),
                         '输送':('输送','槽道移动','沿槽道'), '分装/包装':('分装','包装','装盒')}.items():
        if any(term in positive for term in terms) and stage not in stages:stages.append(stage)
    return {'positive_description':positive,'verified_objects':[x for x in OBJECTS if x in positive],
            'dosage_form':[x for x in FORMS if x in positive] or ['不确定'],
            'process':stages or ['不确定']}
