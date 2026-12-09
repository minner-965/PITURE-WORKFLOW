from pathlib import Path
import sys
ep=Path(__file__).resolve().parent
sys.path.insert(0,str(ep.parent))
from compose import compose

metadata=dict(account='跨境白皮书',number=1,date='2025-01-02',title='再聊辅酶Q10-写着还原型就够量吗',series='商品标签观察',music='comparison',lightCaptionScenes=[0,4],
    source='https://mp.weixin.qq.com/s?__biz=MzA3NTM5NjI0OA==&mid=2663977627&idx=1&sn=75375f0c7b8507b55cfc64227c004217')
groups=[
    ['写着还原型，就够量吗？'],
    ['二零二五年一月，','跨境白皮书记录了一起','辅酶Q十的投诉。','文章说，消费者送检后，','涉事商品下架。'],
    ['作者提醒，先问用的是什么。','是还原型，还是氧化型？','也可能两种都用了。'],
    ['再问还原型到底加了多少。','包装写了原料类型，','还得把标示的含量','和检测项目对上。'],
    ['有厂家还提出，','部分机构检测还原型可能有困难。','作者注明，','这个说法当时尚未向检测机构核实。'],
]
metadata['captionReplace']={'二零二五年一月':'2025 年 1 月'}
shots=[
    ('front','辅酶 Q10','<h1>写着还原型，<br><em>就够量吗？</em></h1><figure><img src="assets/softgel.jpg" alt=""></figure>'),
    ('case','2025 年 1 月原文记述','<h2>一次送检之后</h2><figure><img src="assets/lab.jpg" alt=""></figure><div class="trace"><b>消费者送检</b><i></i><b>涉事商品下架</b></div>'),
    ('split','先看原料类型','<h2>用的究竟<br>是哪一种？</h2><div class="feature-panel"><div class="comparison"><b>还原型</b><span>01</span></div><div class="comparison"><b>氧化型</b><span>02</span></div></div><p class="hint">原文也提到了两种原料混用的情况。</p>'),
    ('amount','再看标示的含量','<h2>还原型，<br>实际有多少？</h2><div class="feature-panel"><div class="match"><small>包装标示</small>原料类型和含量</div><div class="match"><small>对照报告</small>实际检测的项目</div></div>'),
    ('last','原文留下的疑问','<h2>检测方法<br>也有争议？</h2><div class="conclusion"><b>这是厂家的说法</b><span>作者当时尚未向检测机构核实。</span></div>'),
]
def animation(s):
    js=[]
    for i in (0,1):
        js.append(f'tl.fromTo("#shot{i} img",{{scale:1.01,x:0}},{{scale:1.074,x:{7 if i==0 else -9},duration:{s[i]["duration"]:.4f},ease:"none"}},{s[i]["start"]:.4f});')
    for i,selector,j in [(1,'.trace i',3),(2,'.comparison:nth-child(2)',1),(3,'.match:last-child',2),(4,'.conclusion span',2)]:
        t=s[i]['captions'][j]['start']
        js.append(f'tl.fromTo("#shot{i} {selector}",{{x:16,opacity:.56}},{{x:0,opacity:1,duration:.42,ease:"sine.out"}},{t:.4f});')
    return ''.join(js)
compose(ep,metadata,groups,shots,animation)
