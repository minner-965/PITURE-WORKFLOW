"""Layouts built around the evidence in an article, shared by the two renderers."""
from html import escape
from pathlib import Path

looks={'archive-table','isometric','swiss','blueprint','collage','stations','kinetic','newsprint','receipt-roll','brand-portrait'}
dark={'blueprint','kinetic','brand-portrait'}

def rows_html(rows):
    return ''.join('<div class="at-row"><small>'+escape(a)+'</small><strong>'+escape(b)+'</strong></div>' for a,b in rows)

def photo(ep,name):
    if not name: return ''
    if Path(name).name!=name or not (ep/'film'/'assets'/name).is_file():
        raise ValueError('本集指定素材不存在：'+name)
    return '<img class="at-photo" src="assets/'+escape(name,quote=True)+'" alt="">'

def evidence_panel(ep,document):
    label=escape(document['label']);focus=escape(document['focus'])
    return ('<div class="record-panel"><div class="record-source">'+label+'</div>'
            '<div class="record-paper">'+photo(ep,document['asset'])+'</div><div class="record-focus">'+focus+'</div></div>')

def project(x,y,z):
    return (378+43*(x-y),350+24*(x+y)-47*z)

def solid(x,y,z,w,d,h,palette):
    def face(points,ink):
        vertices=' '.join(f'{a:.1f},{b:.1f}' for a,b in (project(*v) for v in points))
        return '<polygon points="'+vertices+'" fill="'+ink+'"/>'
    return (face([(x,y+d,z),(x+w,y+d,z),(x+w,y+d,z+h),(x,y+d,z+h)],palette[1])+
            face([(x+w,y,z),(x+w,y+d,z),(x+w,y+d,z+h),(x+w,y,z+h)],palette[2])+
            face([(x,y,z+h),(x+w,y,z+h),(x+w,y+d,z+h),(x,y+d,z+h)],palette[0]))

def warehouse(stage):
    floor=('#bfd6bc','#739c82','#547b6b')
    metal=('#648e83','#446c66','#31574f')
    wood=('#e8ad67','#c88047','#a46138')
    art=[solid(-3.5,-2.6,0,7,5.2,.22,floor)]
    for a,b in [(-2.7,-1.7),(.25,-1.7)]:
        for xx,yy in [(a,b),(a+2.12,b),(a,b+1.08),(a+2.12,b+1.08)]:
            art.append(solid(xx,yy,.20,.10,.10,3.06,metal))
        for level in (.58,1.8,3.0):
            art.append(solid(a-.05,b-.05,level,2.35,1.30,.09,metal))
            if level<2:
                for dx in (.15,1.22):
                    art.append(solid(a+dx,b+.14,level+.09,.68,.72,.65,wood))
    art.append('<g class="moving-parcel">'+solid(-.65,1.62,.22,.95,.78,.84,wood)+'</g>')
    if stage in (1,2,4):
        art.append('<g class="ledger-tab"><path d="M133 285l106 11 2 141-106-14z" fill="#f8f4dd" stroke="#376353" stroke-width="3"/><path d="M148 309l74 7m-72 20 67 6m-67 20 65 6m-65 20 65 6" stroke="#6f8978" fill="none" stroke-width="4"/></g>')
    if stage in (2,3,4):
        art.append('<g class="scan-sweep"><path d="M315 360l110 58 76-42" fill="none" stroke="#c24c29" stroke-width="7" stroke-linecap="round"/></g>')
    if stage==3:
        art.append('<path class="scan-sweep" d="M158 415 Q257 510 368 452 T559 397 l-10-11m10 11-18 4" fill="none" stroke="#a44831" stroke-width="6" stroke-dasharray="12 5"/>')
    if stage==4:
        art.append('<g class="scan-sweep"><circle cx="219" cy="388" r="25" fill="#245f4d"/><path d="m205 387 9 10 17-21" fill="none" stroke="#f6f3d8" stroke-width="6"/></g>')
    views=['160 147 480 360','104 116 575 417','100 138 510 395','120 100 565 425','90 150 565 392']
    return '<svg class="at-warehouse" viewBox="'+views[stage]+'" aria-hidden="true">'+''.join(art)+'</svg>'

def generic_spec(plan,index):
    sc=plan['scenes'][index]
    rows=sc.get('route') or [(sc['focus'],sc['note'])]
    return dict(term=sc['focus'],note=sc['note'],quote='' if plan.get('publicBrand') else sc.get('quote',''),rows=rows,
                label='',asset=sc.get('photo',''))

def headline(plan,index):
    sc=plan['scenes'][index]
    return sc.get('design',{}).get('head') or (sc['voice'] if index==0 else sc['head'])

def panel(ep,plan,look,index):
    sc=plan['scenes'][index]
    data={**generic_spec(plan,index),**sc.get('design',{})}
    term,note,label=map(escape,(data['term'],data['note'],data['label']))
    quote=escape(data.get('quote',''))
    mark=data.get('mark','')
    if mark and escape(mark) in quote:
        quote=quote.replace(escape(mark),'<mark>'+escape(mark)+'</mark>',1)
    image=photo(ep,data.get('asset'))
    if image and data.get('view')=='specimen' and look in ('blueprint','kinetic'):
        caption=escape(data['specimen'])
        return ('<figure class="subject-photo"><div class="subject-window">'+image+
                '</div><figcaption>'+caption+'</figcaption></figure>')
    label_html='<span class="at-label">'+label+'</span>' if label else ''
    content=rows_html(data['rows'])
    if look=='brand-portrait':
        # Source quotation and factory application have different speakers.
        words=(quote if index in (1,2) and quote else note)
        company=sc.get('evidenceKind') in ('company','application')
        byline='万物荟 · 产品举例' if company else ('' if plan.get('publicBrand') else escape(plan['publisher']))
        if image:
            art='<div class="portrait-photo">'+image+'</div>'
        else:
            art='<div class="portrait-rule"></div>'
        return ('<div class="portrait-film portrait-beat-'+str(index)+'">'+art+
                '<div class="portrait-caption"><b>'+term+'</b><p>'+words+
                '</p><small>'+byline+'</small></div></div>')
    if look=='archive-table':
        paper=('<div class="at-source">'+label_html+'<blockquote>'+quote+'</blockquote><p>'+note+'</p></div>')
        if data.get('view') in ('dates','index','closing'):
            paper=label_html+'<div class="at-dates">'+content+'</div>'
        elif data.get('view')=='lens':
            paper=label_html+'<div class="at-source"><blockquote>'+quote+'</blockquote></div><div class="at-loupe">'+escape(mark)+'</div>'
        if image:
            paper='<div class="at-specimen">'+image+'</div>'+paper
        body='<div class="at-mount'+(' with-archive-image' if image else '')+'">'+paper+'</div>'
    elif look=='isometric' and data.get('warehouse'):
        if image:
            visual='<div class="iso-evidence"><div class="iso-shot">'+image+'</div>'+warehouse(index)+'</div>'
        else:
            visual=warehouse(index)
        body=label_html+visual+'<div class="iso-key">'+content+'</div>'
    elif look=='isometric':
        body=label_html+'<div class="at-model">'+''.join('<div class="iso-object"><i></i><strong>'+escape(a)+'</strong><span>'+escape(b)+'</span></div>' for a,b in data['rows'])+'</div>'
    elif look=='stations':
        if not sc.get('route') and 'design' not in sc:
            start=max(0,min(index-1,len(plan['scenes'])-3))
            content=rows_html([(s['focus'],s['note']) for s in plan['scenes'][start:start+3]])
        body=label_html+'<div class="at-line">'+content+'</div>'
    elif look=='newsprint':
        body='<div class="at-lead">'+term+'</div><div class="at-column"><blockquote>'+quote+'</blockquote><p>'+note+'</p></div>'
    elif look=='blueprint':
        body='<div class="at-draft"><i class="draft-rule"></i><strong>'+term+'</strong><span>'+note+'</span></div>'
    elif look=='receipt-roll':
        body='<div class="at-roll">'+label_html+content+'<div class="at-tear"></div></div>'
    elif look=='kinetic':
        body='<div class="at-typeword">'+term+'</div><div class="at-answer">'+note+'</div>'
    elif look=='collage':
        body='<div class="at-scrap">'+term+'</div><div class="at-cutout">'+note+'</div>'+('<blockquote>'+quote+'</blockquote>' if quote else '')
    else:
        body='<div class="at-grid"><div class="at-signal"></div><strong>'+term+'</strong><span>'+note+'</span></div>'
    if image and look not in ('archive-table','isometric'):
        body='<div class="at-library-strip">'+image+'</div>'+body
    if image and look=='isometric' and not data.get('warehouse'):
        body='<div class="at-library-strip">'+image+'</div>'+body
    return '<div class="at-plate at-view-'+str(index)+'">'+body+'</div>'

def animate(index,sc):
    root='#shot'+str(index)
    start=sc['start']
    cue=sc['captions'][min(1,len(sc['captions'])-1)]['start']
    return (f'tl.fromTo("{root}",{{"--in":0,"--travel":0}},{{"--in":1,"--travel":1,duration:1.08,ease:"power2.out"}},{start:.5f});'
            f'tl.fromTo("{root}",{{"--reveal":0}},{{"--reveal":1,duration:.65,ease:"sine.out"}},{max(cue,start+.3):.5f});')
