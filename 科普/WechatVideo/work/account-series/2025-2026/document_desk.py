"""Animate the short excerpts an editor has selected from a verified article."""
from html import escape


def scene(plan,index):
    desk=plan['documentDesk']
    item=desk['panels'][index]
    text=escape
    kind=item['kind']
    heading='h1' if index==0 else 'h2'
    lines=''.join('<span>'+text(line)+'</span>' for line in item['title'])
    body=('<div class="ex-context">'+text(item['context'])+'</div>'
          f'<{heading} class="ex-title">{lines}</{heading}>')
    if kind=='opening':
        body+=('<div class="ex-specimen"><div class="ex-sheet"><small>'+text(item['label'])+'</small>'
               '<strong>'+text(desk['term'])+'</strong><i class="ex-pencil"></i></div>'
               '<i class="ex-glass" aria-hidden="true"></i></div>')
    elif kind in ('arrival','label'):
        if kind=='arrival':
            panel=('<div class="ex-term-slide"><small>'+text(item['label'])+'</small><strong>'+
                   text(desk['term'])+'</strong></div>')
        else:
            panel=''.join('<div class="ex-field"><small>'+text(source)+'</small><strong>'+
                          text(item['field'])+'</strong></div>' for source in item['sources'])
        body+=('<div class="ex-window '+kind+'-window">'+panel+'</div><div class="ex-footage-caption">'
               '<span class="ex-clip-credit">'+text(item['clipLabel'])+'</span><span class="ex-record-credit">'+
               text(item['stillLabel'])+'</span></div>')
    elif kind=='passages':
        rows=[]
        for n,excerpt in enumerate(item['passages']):
            literal=excerpt['quote']
            if literal not in plan['scenes'][index]['evidenceText']:
                raise ValueError('引证摘句未能在该集原文中核实：'+literal)
            rows.append(f'<div class="ex-quote-row row-{n}"><small>'+text(excerpt['label'])+
                        '</small><blockquote><span>'+text(literal)+'</span><i></i></blockquote></div>')
        body+=('<div class="ex-proof"><div class="ex-proof-source">'+text(item['source'])+
               '</div>'+''.join(rows)+'</div>')
    elif kind=='request':
        body+=('<div class="ex-message"><div class="ex-recipient">'+text(item['recipient'])+'</div><p>'+
               '<br>'.join(text(x) for x in item['message'])+'</p><div class="ex-enclosure">'
               '<i aria-hidden="true"></i><span>'+text(item['attachment'])+'</span></div></div>')
    return ('ex-page ex-'+kind+' edition-archive-table','',body)


def animate(scenes,desk):
    moves=[]
    for i,(s,item) in enumerate(zip(scenes,desk['panels'],strict=True)):
        start=s['start']
        def tween(selector,begin,end,time):
            moves.append(f'tl.fromTo("#shot{i} {selector}",{{{begin}}},{{{end}}},{time:.5f});')
        def beat(words):
            return next(c['start'] for c in s['captions'] if words in c['text'])
        kind=item['kind']
        tween('.ex-title','y:12','y:0,duration:.31,ease:"power2.out"',start)
        if kind=='opening':
            tween('.ex-glass','x:56,rotation:-6','x:0,rotation:0,duration:.6,ease:"power2.out"',start)
            tween('.ex-pencil','scaleX:.55,transformOrigin:"left"','scaleX:1,duration:.37,ease:"sine.out"',start+.10)
        elif kind in ('arrival','label'):
            cut=start+item['clipFrames']/30
            moves.append(f'tl.set("#shot{i} .ex-clip-credit",{{visibility:"hidden"}},{cut:.5f});')
            moves.append(f'tl.set("#shot{i} .ex-record-credit",{{visibility:"visible"}},{cut:.5f});')
            selector='.ex-term-slide' if kind=='arrival' else '.ex-field'
            tween(selector,'x:14','x:0,duration:.42,stagger:.08,ease:"power2.out"',cut)
        elif kind=='passages':
            reveal=beat(item['nextCue'])
            tween('.row-0 blockquote i','scaleX:.10,transformOrigin:"left"','scaleX:1,duration:.52',start+.10)
            tween('.row-1','opacity:.56','opacity:1,duration:.28',reveal)
            tween('.row-1 blockquote i','scaleX:0,transformOrigin:"left"','scaleX:1,duration:.46',reveal)
        elif kind=='request':
            tween('.ex-message','rotation:-1,x:-14','rotation:0,x:0,duration:.45,ease:"power2.out"',start)
            tween('.ex-enclosure','x:18,opacity:.65','x:0,opacity:1,duration:.43,ease:"power2.out"',start+.20)
    return ''.join(moves)
