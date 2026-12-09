"""Parallel parcel journeys, followed by footage on the factory floor."""
from html import escape


def parcel(label, variant):
    return (f'<div class="parcel parcel-{variant}" aria-label="{escape(label)}" data-layout-allow-overlap>'
            '<i class="parcel-front"></i><i class="parcel-side"></i><i class="parcel-top"></i>'
            '<i class="tape-top"></i><i class="tape-front"></i>'
            f'<b class="parcel-tag">{escape(label)}</b></div>')


def scene(plan, i):
    story=plan['parcelStory']
    a,b=map(escape,story['paths'])
    parts=[]
    if i==0:
        parts=['<div class="camera-shade"></div><div class="hook-scene" data-layout-allow-overlap>',
               '<div class="place-mark">同从香港寄出</div><div class="pair-intro">',
               parcel('A','intro-a'),parcel('B','intro-b'),'</div></div>']
    elif i==1:
        receipt=''.join('<div class="slip-line"><dt>'+escape(k)+'</dt><dd>'+escape(v)+'</dd></div>'
                        for k,v in story['receipt'])
        parts=[f'<div class="lane-name"><b>A</b>{a}</div><h2 class="route-heading">先看<span>订单。</span></h2>',
               '<div class="receipt-printer" data-layout-allow-overlap><i class="printer-slot"></i>'
               '<div class="order-slip"><p>跨境电商订单</p><dl>',receipt,
               '</dl><div class="slip-origin">境外商家直接发货</div></div></div>',
               '<div class="order-route" data-layout-allow-overlap><i></i><span>境外发货</span><span>内地收件</span><b></b></div>']
    elif i==2:
        parts=[f'<div class="lane-name"><b>B</b>{b}</div><h2 class="route-heading">个人收件。<span>自己用。</span></h2>',
               '<div class="personal-stage" data-layout-allow-overlap>',parcel('A','compare-a'),parcel('B','compare-b'),
               '</div><div class="parcel-legend"><span>平台下单</span><span>个人自用</span></div>',
               '<p class="common-origin">同一寄件地，两种判断依据</p>']
    elif i==3:
        parts=['<div class="camera-shade"></div><div class="location-tag">香港<span>万物荟工厂</span></div>',
               '<h2 class="field-head">瓶装<span>硬胶囊</span></h2>']
    else:
        parts=['<div class="camera-shade"></div><div class="sample-label">拿到样瓶</div>',
               '<div class="end-screen" data-layout-allow-overlap><h2>发货之前</h2>'
               '<div class="end-line"><b>样瓶</b><i>→</i><span>对商品页</span></div>'
               '<div class="end-line"><b>订单</b><i>→</i><span>问平台</span></div></div>']
    name=('dock','order','personal','factory','closing')[i]
    return ('dispatch dispatch-'+name+' edition-parcel-story','', ''.join(parts))


def animate(timing):
    a,b,c,d,e=[s['start'] for s in timing]
    js=[
        f'tl.fromTo(".parcel-intro-a",{{x:-55,rotation:-5}},{{x:0,rotation:0,duration:.48,ease:"power3.out"}},{a+.04});',
        f'tl.fromTo(".parcel-intro-b",{{x:55,rotation:5}},{{x:0,rotation:0,duration:.48,ease:"power3.out"}},{a+.16});',
        f'tl.fromTo(".order-slip",{{y:-102,opacity:.18}},{{y:0,opacity:1,duration:.78,ease:"power2.out"}},{b+.22});',
        f'tl.fromTo(".slip-line",{{opacity:.42}},{{opacity:1,stagger:.55,duration:.32}},{b+1.2});',
        f'tl.fromTo(".order-route b",{{x:0}},{{x:625,duration:2.75,ease:"power1.inOut"}},{b+4.8});',
        f'tl.fromTo(".parcel-compare-b",{{x:-178,y:-44,scale:1.26}},{{x:0,y:0,scale:1,duration:.68,ease:"power3.inOut"}},{c+4.15});',
        f'tl.fromTo(".parcel-compare-a",{{x:-130,opacity:0}},{{x:0,opacity:1,duration:.60}},{c+4.20});',
        f'tl.fromTo(".parcel-legend,.common-origin",{{opacity:0}},{{opacity:1,stagger:.18,duration:.32}},{c+4.48});',
        f'tl.fromTo(".field-head",{{y:22,opacity:.36}},{{y:0,opacity:1,duration:.42}},{d+.10});',
        f'tl.set(".end-screen",{{visibility:"visible"}},{e+3.5});',
        f'tl.fromTo(".end-line",{{x:-44,opacity:.3}},{{x:0,opacity:1,stagger:.42,duration:.43}},{e+3.54});',
    ]
    return ''.join(js)
