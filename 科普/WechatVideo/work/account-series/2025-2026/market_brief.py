"""A vertical news package: field pictures, a channel illustration and a buyer's form."""
from html import escape


def broadcast():
    return '''<svg class="studio-art" viewBox="0 0 850 500" aria-hidden="true">
    <g stroke="#4b6971" fill="none" stroke-width="2.4">
      <path d="M0 381H850M0 444H850M70 0V500M805 0V500" stroke-dasharray="3 13"/>
      <path d="M115 396L245 320M685 394L573 320" stroke-dasharray="6 11"/>
    </g>
    <g class="studio-lamp" fill="none" stroke-linecap="round">
      <path d="M165 243V401M165 379L113 431M165 379L208 431" stroke="#90aaa7" stroke-width="9"/>
      <ellipse cx="165" cy="174" rx="71" ry="75" transform="rotate(-12 165 174)" stroke="#a9f36b" stroke-width="17"/>
      <ellipse cx="165" cy="174" rx="50" ry="53" transform="rotate(-12 165 174)" stroke="#5c7d75" stroke-width="3"/>
    </g>
    <g class="studio-phone">
      <rect x="291" y="26" width="227" height="419" rx="34" fill="#122b37" stroke="#e0f1dc" stroke-width="9"/>
      <rect x="306" y="44" width="197" height="380" rx="20" fill="#36515c"/>
      <path d="M306 294L503 143V424H306Z" fill="#415f67"/>
      <rect x="365" y="40" width="81" height="13" rx="7" fill="#122b37"/>
      <circle cx="405" cy="197" r="41" fill="#ddebd4"/>
      <path d="M335 326C339 272 366 247 405 247S472 274 479 326Z" fill="#c2d8bf"/>
      <path d="M323 342H451M323 373H423" stroke="#87a7a5" stroke-width="9" stroke-linecap="round"/>
      <rect x="321" y="73" width="54" height="18" rx="9" fill="#a8f568"/>
    </g>
    <g class="airwaves" fill="none" stroke-linecap="round" stroke-width="9">
      <path d="M570 179Q613 216 570 254" stroke="#a9f36b"/>
      <path d="M599 148Q680 216 599 285" stroke="#83bb78"/>
      <path d="M628 117Q746 216 628 316" stroke="#547b70"/>
    </g></svg>'''


def street():
    return '''<svg class="city-art" viewBox="0 0 850 475" aria-hidden="true">
    <defs><pattern id="news-windows" width="23" height="26" patternUnits="userSpaceOnUse">
      <rect x="5" y="4" width="10" height="13" fill="#789793"/></pattern></defs>
    <path d="M0 276L88 204L167 243L293 119L452 246L601 132L722 215L850 100V477H0Z" fill="#39555e"/>
    <g fill="#526e74"><path d="M0 164H82V461H0ZM66 225H138V461H66ZM623 166H697V461H623ZM691 88H757V461H691ZM744 195H849V461H744Z"/>
    <path d="M112 138H182V461H112ZM517 183H577V461H517ZM583 131H612V461H583Z"/></g>
    <path d="M9 176H69V434H9ZM125 150H173V429H125ZM634 177H682V422H634ZM700 102H747V424H700ZM765 211H837V425H765Z" fill="url(#news-windows)"/>
    <path d="M211 359V443M550 359V443" stroke="#a5b9af" stroke-width="13"/>
    <path d="M0 444H850" stroke="#869d96" stroke-width="4"/>
    <g class="billboard"><path d="M167 104L601 79V339L167 368Z" fill="#101f2b" stroke="#bed4c8" stroke-width="5"/>
      <path d="M180 117L587 93V326L180 351Z" fill="#5c8c82"/>
      <path d="M183 344L338 153L416 204L498 114L587 108V326Z" fill="#b1e57c"/>
      <circle cx="260" cy="187" r="37" fill="#e4f4d8"/>
      <path d="M179 294L279 239L374 334L180 352Z" fill="#83ad88"/></g></svg>'''


def pouch():
    return '''<svg class="pouch-art" viewBox="0 0 850 490" aria-hidden="true">
    <g transform="translate(184,60) rotate(-8 58 180)">
      <path d="M0 0H133L128 363H4Z" fill="#e3e4c9" stroke="#b3c4ab" stroke-width="4"/>
      <path d="M7 18H127M5 340H127" stroke="#77918a" stroke-width="6" stroke-dasharray="4 5"/>
      <path d="M18 72H107M19 92H84" stroke="#879e92" stroke-width="5"/>
    </g>
    <g fill="none" stroke="#b3e992" stroke-width="4" stroke-dasharray="8 7"><path d="M375 230H447M427 211L449 230L427 249"/></g>
    <g transform="translate(492 117)" stroke="#c0d9ba" stroke-width="4" stroke-linejoin="round">
      <path d="M0 68L108 9L223 55L117 119Z" fill="#9dba9e"/>
      <path d="M0 68L117 119V280L0 224Z" fill="#658e79"/>
      <path d="M117 119L223 55V211L117 280Z" fill="#375e5b"/>
    </g></svg>'''


def cuepoint(captions, fragment, default):
    return next((c['start'] for c in captions if fragment and fragment in c['text']),default)


def scene(plan,index):
    item=plan['marketBrief'][index]
    kind=item['kind']
    title=''.join('<span>'+escape(line)+'</span>' for line in item['title'])
    heading='h1' if not index else 'h2'
    if kind in ('opening','workshop'):
        graphic=pouch() if kind=='workshop' else ''
    elif kind=='broadcast':
        graphic=broadcast()
    elif kind=='street':
        graphic=street()+('<div class="price-insert"><span>'+escape(item['priceScope'])+
                           '</span><strong>'+escape(item['price'])+'</strong></div>')
    else:
        fields=''.join('<div class="form-entry"><b>'+escape(name)+'</b><span></span><i>'+escape(unit)+'</i></div>'
                       for name,unit in item['fields'])
        graphic='<div class="quote-form"><h3>'+escape(item['formTitle'])+'</h3>'+fields+'</div>'
    body=('<div class="news-brand"><i></i>'+escape(plan['designSeries'])+'</div>'
          '<div class="news-location">'+escape(item['channel'])+'</div>'
          f'<{heading} class="news-title">{title}</{heading}>'
          '<div class="news-frame">'+graphic+'</div>'
          '<div class="news-strap"><b>'+escape(item['label'])+'</b><span>'+escape(item['detail'])+'</span></div>')
    return ('news-page news-'+kind+' edition-market-brief','',body)


def animate(scenes,items):
    js=[]
    for i,(s,item) in enumerate(zip(scenes,items,strict=True)):
        at=s['start']
        def tween(selector,begin,end,when):
            js.append(f'tl.fromTo("#shot{i} {selector}",{{{begin}}},{{{end}}},{when:.4f});')
        tween('.news-title','x:-18,opacity:.8','x:0,opacity:1,duration:.27,ease:"power2.out"',at)
        tween('.news-strap','scaleX:.96,transformOrigin:"left center"','scaleX:1,duration:.35,ease:"power2.out"',at+.04)
        if item['kind']=='broadcast':
            tween('.studio-phone','y:19','y:0,duration:.65,ease:"power2.out"',at+.02)
            tween('.airwaves','opacity:.28','opacity:1,duration:1.4,ease:"sine.out"',at+.48)
        elif item['kind']=='street':
            tween('.billboard','x:-16','x:0,duration:.65,ease:"power2.out"',at+.08)
            mark=cuepoint(s['captions'],item['priceCue'],at+s['duration']*.55)
            tween('.price-insert','opacity:0,y:24','opacity:1,y:0,duration:.32,ease:"power2.out"',mark)
        elif item['kind']=='quote':
            tween('.form-entry','x:-12,opacity:.6','x:0,opacity:1,stagger:.19,duration:.47,ease:"power2.out"',at+.18)
    return ''.join(js)
