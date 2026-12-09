from pathlib import Path
import sys
ep=Path(__file__).resolve().parent
sys.path.insert(0,str(ep.parent))
from compose import compose
metadata=dict(account='检验检疫与跨境电商',number=1,date='2025-01-08',title='白兰地进了保税仓为何还发不出',series='保税仓经营观察',music='process',lightCaptionScenes=[0,1,4],
    source='https://mp.weixin.qq.com/s?__biz=MzI5MTQ1NjMxNw==&mid=2247485492&idx=1&sn=945d5249a9915f3c6f1c531f9e976cbc',captionReplace={'二零二五年一月':'2025 年 1 月'})
groups=[
    ['货进了仓，怎么还发不出？'],
    ['二零二五年一月，','原文记录了白兰地卖家的困境。','按文中的说法，','滞留保税仓的货值有几千万元。'],
    ['此前，商务部已宣布','临时反倾销措施，','针对的是欧盟原产的相关白兰地。'],
    ['卖家碰到了两个关口。','文章说，在途的货遇到入仓申报困难；','已经在库的货，','也有包裹申报后被退单。'],
    ['当时怎么办？','作者提到两条路，','退运到海外仓，','或者转一般贸易销售。','两条路都要搬货，','也都会多一笔物流成本。'],
]
shots=[
    ('lead','白兰地 · 2025 年初','<h1>货进了仓，<br><i>怎么还发不出？</i></h1><figure><img src="assets/cases.jpg" alt=""></figure>'),
    ('number','原文估算的滞仓货值','<h2><i>几千万元</i></h2><figure><img src="assets/dock.jpg" alt=""></figure><p class="ex">2025 年 1 月，文中记录的卖家处境</p>'),
    ('policy','当时的政策背景','<h2>临时措施，<br>针对哪些货？</h2><div class="feature-panel"><div class="row"><small>措施</small><b>临时反倾销</b></div><div class="row"><small>涉及产品</small><b>欧盟原产的<br>相关白兰地</b></div></div>'),
    ('stops','文章记录的两个关口','<h2>在途和在库，<br>各卡在哪儿？</h2><div class="list-panel"><div class="checkpoint"><i></i><b>在途</b><span>入仓申报遇到困难</span></div><div class="checkpoint"><i></i><b>在库</b><span>包裹申报后被退单</span></div></div>'),
    ('routes','作者当时提出的选项','<h2>想把货运走，<br><i>还要算成本。</i></h2><div class="conclusion"><div class="route"><small>一种选择</small><b>退运到海外仓</b></div><div class="route"><small>另一种选择</small><b>转一般贸易销售</b></div></div><p class="byline">原作　崔判聊CBEC · XIAOYI349</p>'),
]
def animation(s):
    js=[]
    for i in (0,1):
        js.append(f'tl.fromTo("#shot{i} img",{{scale:1.01,x:0}},{{scale:1.078,x:{-7 if i else 8},duration:{s[i]["duration"]:.4f},ease:"none"}},{s[i]["start"]:.4f});')
    for i,selector,j in [(1,'h2',3),(2,'.row:last-child',2),(3,'.checkpoint:last-child',2),(4,'.route:last-child',3)]:
        when=s[i]['captions'][j]['start']
        js.append(f'tl.fromTo("#shot{i} {selector}",{{x:14,opacity:.61}},{{x:0,opacity:1,duration:.42,ease:"sine.out"}},{when:.4f});')
    return ''.join(js)
compose(ep,metadata,groups,shots,animation)
