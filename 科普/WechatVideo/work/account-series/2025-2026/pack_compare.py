"""A price ticket, an opened pair of powder cartons and a same-price comparison."""
from html import escape


def carton(side):
    left=side=='left'
    face,edge,top=('#efd4a8','#c59e6e','#f9e8cd') if left else ('#96c7b9','#618f87','#c7e1d0')
    accent='#ad5239' if left else '#276b60'
    packs=[(89,42),(138,42),(187,42)] if left else [(80+i*26,18) for i in range(6)]
    sticks=''.join(f'<g transform="translate({x} {77+abs(143-x)*.12:.1f})">'
                   f'<path d="M0 0H{w}L{w-2} 146H2Z" fill="#fff0ce" stroke="{accent}" stroke-width="3"/>'
                   f'<path d="M4 9h{w-8}m-{w-8} 7h{w-8}" fill="none" stroke="{accent}" stroke-width="2"/>'
                   f'<rect x="5" y="42" width="{w-10}" height="14" rx="3" fill="{accent}" opacity=".7"/></g>' for x,w in packs)
    return f'''<svg class="pack-box {side}-box" viewBox="0 0 354 370" aria-hidden="true">
    <ellipse cx="184" cy="327" rx="143" ry="18" fill="#12372d" opacity=".13"/>
    <g stroke="#526052" stroke-width="3.5" stroke-linejoin="round">
      <path d="M32 171L104 125L313 150L243 205Z" fill="#86765c"/>
      <path d="M37 169L104 138L300 154L242 193Z" fill="#6c6052"/>
      <g class="pack-sticks">{sticks}</g>
      <path d="M32 170L242 197V321L32 288Z" fill="{face}"/>
      <path d="M242 197L313 147V272L242 321Z" fill="{edge}"/>
      <path d="M33 239L242 268V281L33 251Z" fill="{accent}" stroke="none"/>
      <path d="M242 268L312 221V234L242 281Z" fill="{accent}" stroke="none" opacity=".84"/>
      <g class="box-lid"><path d="M25 163L103 119L319 143L242 197Z" fill="{top}"/>
      <path d="M25 163L242 197V209L25 176Z" fill="{face}"/>
      <path d="M242 197L319 143V155L242 209Z" fill="{edge}"/>
      <path d="M111 131L185 141" fill="none" stroke="#818c78" stroke-width="2" stroke-dasharray="5 5"/></g>
    </g></svg>'''


def scene(plan,index):
    data=plan['packComparison']
    titles=data['titles']
    def h(value):
        return escape(value)
    if index==0:
        graphic=('''<svg class="tag-string" viewBox="0 0 1080 540" aria-hidden="true"><path d="M1071 -19C1025 36 1104 124 928 154S706 253 809 401" stroke="#aeb9a1" stroke-width="7" fill="none"/></svg>'''
                 '<div class="ticket-place"><div class="paper-ticket"><i class="ticket-ring"></i>'
                 '<span class="ticket-scope">'+h(data['scope'])+'</span><div class="ticket-face">'
                 '<span>'+h(data['qualifier'])+'</span><strong>'+h(data['price'])+'</strong><em>'+h(data['unit'])+'</em></div>'
                 '<div class="ticket-tear"></div><div class="ticket-caption">'+h(data['type'])+'</div></div></div>'
                 '<h1 class="desk-question">'+h(titles[0])+'</h1>')
    elif index==1:
        graphic=('<h2 class="desk-heading">'+h(titles[1])+'</h2><div class="pack-back">'
                 '<div class="fold"></div><div class="back-label"><strong>净含量</strong>'
                 '<div><span>每盒条数</span><i></i></div><div><span>每条克数</span><i></i></div></div></div>'
                 '<div class="source-slip"><small>'+h(data['sourceLabel'])+'</small><p>“'+h(data['excerpt'])+'”</p></div>')
    elif index==2:
        graphic=('<div class="pair-condition">'+h(data['condition'])+'</div><h2 class="desk-heading">'+h(titles[2])+'</h2>'
                 '<div class="box-pair">'+''.join('<div>'+carton(side)+'<b>'+h(label)+'</b>'
                 '<span class="pack-detail">'+h(detail)+'</span></div>' for side,label,detail in
                 [('left','左盒',data['leftDetail']),('right','右盒',data['rightDetail'])])+'</div>')
    elif index==3:
        graphic=('<div class="pair-condition">'+h(data['condition'])+'</div>'
                 '<div class="answer-wrap"><h2 class="desk-heading">'+h(titles[3])+'</h2>'
                 '<div class="compare-labels"><div><small>左盒</small><b>粉的总克数较多</b></div>'
                 '<div><small>右盒</small><b>粉的总克数较少</b></div></div>'
                 '<p class="answer-note">同样的钱，左盒每克更便宜。</p></div>'
                 '<div class="formula-wrap"><h2 class="desk-heading">盒价不同时</h2>'
                 '<div class="fraction"><div>一盒的价格</div><i></i><div>整盒粉的净含量<small>克</small></div></div>'
                 '<p class="formula-result">算出来的，就是每克的价格。</p></div>')
    else:
        graphic=('<h2 class="desk-heading">'+h(titles[4])+'</h2><div class="scale-window"></div>'
                 '<small class="field-label">'+h(data['fieldLabel'])+'</small><div class="sample-message">'
                 '<strong>'+h(data['messageTitle'])+'</strong><div><b>每条</b><i></i><span>克</span></div>'
                 '<div><b>每盒</b><i></i><span>条</span></div></div>')
    return ('desk-page desk-'+('price','unfold','choice','answer','message')[index]+' edition-pack-compare','',graphic)


def animate(scenes):
    js=[]
    for i,s in enumerate(scenes):
        start=s['start']
        def beat(fragment):
            return next(c['start'] for c in s['captions'] if fragment in c['text'])
        def motion(selector,first,last,when):
            js.append(f'tl.fromTo("#shot{i} {selector}",{{{first}}},{{{last}}},{when:.5f});')
        if i==0:
            motion('.paper-ticket','rotation:-7,y:-16','rotation:-3,y:0,duration:.52,ease:"power2.out"',start)
            motion('.desk-question','x:-17','x:0,duration:.38,ease:"power2.out"',start+.05)
        if i==1:
            motion('.pack-back','rotation:3,x:16','rotation:-1,x:0,duration:.45,ease:"power2.out"',start)
            motion('.back-label','scale:.95','scale:1,duration:.42,ease:"sine.out"',start+.16)
            motion('.source-slip','y:34,opacity:0','y:0,opacity:1,duration:.32,ease:"power2.out"',beat('开春'))
        if i==2:
            reveal=beat('右盒条数多')
            motion('.box-pair','scale:.91','scale:1,duration:.52,ease:"power2.out"',start)
            motion('.box-lid','y:0,opacity:1','y:-49,rotation:-4,opacity:0,duration:.34,ease:"power2.in"',reveal)
            motion('.pack-sticks','y:66,opacity:0','y:0,opacity:1,duration:.44,ease:"power2.out"',reveal+.12)
            motion('.pack-detail','y:12,opacity:0','y:0,opacity:1,duration:.36,ease:"power2.out"',reveal+.28)
        if i==3:
            motion('.compare-labels','scale:.95','scale:1,duration:.4,ease:"power2.out"',start)
            motion('.answer-note','y:12,opacity:0','y:0,opacity:1,duration:.32',beat('花同样的钱'))
            change=beat('盒价不同')
            motion('.answer-wrap','opacity:1','opacity:0,duration:.16',change-.11)
            motion('.pair-condition','opacity:1','opacity:0,duration:.16',change-.11)
            motion('.formula-wrap','opacity:0,y:22','opacity:1,y:0,duration:.31,ease:"power2.out"',change)
        if i==4:
            motion('.sample-message','y:12','y:0,duration:.38,ease:"power2.out"',start+.08)
            motion('.sample-message i','scaleX:.2,transformOrigin:"left"','scaleX:1,duration:.44,stagger:.14',beat('私信万物荟'))
    return ''.join(js)
