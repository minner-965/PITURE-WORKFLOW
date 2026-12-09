"""Choose how to tell the story before drafting the article or picking its design."""
from material import produced, read, scope, series_rules


# Each treatment specifies a different narrative sequence and compatible existing renderers.
FORMS = {
    '品牌侧写': (('品牌','关”察室','入华故事','品牌观察'), ('品牌侧写短片','纸片拼贴','报刊双栏'),
             '从能辨认这家品牌的一个原文细节开场，随后讲它的一次选择、一个能核实的结果。把原品牌与工厂能为合作商家做的事分清。'),
    '逐项算账': (('成本','佣金','费用','税费','利润','税率','退税'), ('票据拆账','数据看板','瑞士动态排版'),
             '把观众放在报价桌前。从一笔容易漏算的费用切入，按原文依次加入另一项支出，最后说采购前还要问清什么。没有真实金额就用费用项目。'),
    '文件划重点': (('新规','公告','征求意见','草案','禁令','管理办法','标准','修订'), ('档案对读','动态白板','报刊双栏'),
             '从原文件改变的一个条件开场，点出适用对象，沿原文找范围或例外，最后对应到项目采购需要核对的那一项。'),
    '事件还原': (('通报','查获','处罚','查处','召回','纠纷','案件','查封'), ('报刊双栏','档案对读','纪实手记'),
             '从事件中最有用的疑问或结果切入，沿真实证据还原发生了什么、关键判断在哪里。不要补写现场对白。'),
    '实物拆解': (('剂型','胶囊','样品','包装','标签','粉剂','片剂','清单'), ('工程蓝图','杂志图解','纸片拼贴'),
             '把镜头当作观众的眼睛：先指出样品上看得见的一处，接着看第二处。沿它们之间的关系讲一个采购决定。'),
    '双线对照': (('对比','两种','区别','直购','直邮','个人快件','跨境电商海外'), ('线路分站图','等距作业图','瑞士动态排版'),
             '给两种对象同一个起点，沿各自不同的条件走，再在相同场景里并排比较。写清决定结果的是哪一个条件。'),
    '操作跟拍': (('流程','怎么做','库存','盘点','操作','申报','打样'), ('等距作业图','线路分站图','纪实手记'),
             '从现场的一个动作开场，跟着经手人只走最关键的两步，说清拿什么、核对哪里以及结果交给谁。'),
    '数据故事': (('同比','占比','增长','数据','暴增','爆火','销量','市场'), ('数据看板','瑞士动态排版','票据拆账'),
             '先立一个可核实的比较对象，再揭示变化以及文章能支持的解释；设置单位、对象和适用范围。没有可比较数字就讲原文观察。'),
    '现场问答': (('问答','为什么','怎么选','疑问','能否','是否'), ('动态问答','动态白板','瑞士动态排版'),
             '先用商家在对接工厂时会问的短问题，立刻用一个可操作的判断回应，再落到一项能核实的事实。避免虚构采访。'),
    '活动现场速览': (('展会','博览','活动','论坛','峰会','邀请'), ('杂志图解','报刊双栏','瑞士动态排版'),
             '从活动与观众有关的一处议题或展品切入；原文是预告就保持预告口径，点出该场活动能了解什么。'),
}
GENRE_FORMS = {
    '案例复盘':('事件还原','品牌侧写','文件划重点'), '政策时间线':('文件划重点','事件还原','现场问答'),
    '双项比较':('双线对照','现场问答','操作跟拍'), '办事流程':('操作跟拍','文件划重点','现场问答'),
    '数据解读':('数据故事','逐项算账','现场问答'), '问答拆解':('现场问答','操作跟拍','实物拆解'),
    '产品拆解':('实物拆解','品牌侧写','现场问答'), '活动预告':('活动现场速览','品牌侧写','现场问答'),
}


def choose(title, genre='', previous=(), excluded=()):
    def score(name):
        terms,_,_=FORMS[name]
        genre_options=GENRE_FORMS.get(genre,())
        matches=sum((9 if len(w)>=3 else 6) for w in terms if w in title)
        return matches+(5-genre_options.index(name) if name in genre_options else 0)
    ranked=sorted((form for form in FORMS if form not in excluded),key=score,reverse=True)
    viable=[name for name in ranked if score(name)>0]
    if not viable:viable=['现场问答','操作跟拍']
    if previous and viable[0]==previous[0]:
        return next((name for name in viable if name!=previous[0]),'现场问答' if viable[0]!='现场问答' else '双线对照')
    return viable[0]


def prior_forms(source):
    rows=[r for b in read(scope/'公众号制作队列.json').values() for r in b['文章']
          if produced(r) and r['原文']!=source and r.get('累计成片序号')]
    return [r['叙事类型'] for r in sorted(rows,key=lambda r:r['累计成片序号'],reverse=True) if r.get('叙事类型')]


def reference_for(form, source):
    catalog = series_rules['风格参考']
    released = [r for account in read(scope/'公众号制作队列.json').values()
                for r in account['文章'] if produced(r)]
    existing = next((r for r in released if r['原文']==source), None)
    if existing:
        order = sorted(released,key=lambda r:(r['日期'],r.get('时间',''),r['序号']))
        position = existing.get('累计成片序号') or order.index(existing)+1
    else:
        position = len({r['原文'] for r in released})+1
    candidates = [ref for ref in catalog['候选'] if form in ref['forms']]
    if position < catalog['生效总集数'] or not candidates:
        return None
    seen = {}
    for path in scope.glob('*/风格断点.json'):
        if (path.parent/'verified.json').is_file():
            past = read(path)
            ref = past.get('visualReference')
            if ref and past['seriesNumber'] < position:
                seen[ref['name']] = max(seen.get(ref['name'],0), past['seriesNumber'])
    selected = min(candidates, key=lambda ref:seen.get(ref['name'],0))
    return {key:selected[key] for key in ('name','url','technique')} | {'type':form}
