"""Product magazine spread, original pack photographs, factory cutaway, and sample card."""
from html import escape


def scene(plan, index):
    layout = plan['portraitLayout'][index]
    kind = layout['kind']
    title = '<br>'.join(escape(line) for line in layout['title'])
    heading = 'h1' if index == 0 else 'h2'
    text = (f'<div class="portrait-kicker">{escape(layout["kicker"])}</div>'
            f'<{heading} class="portrait-title">{title}</{heading}>')
    if kind == 'cover':
        text += ('<div class="portrait-orbit" aria-hidden="true"><i class="orbit-stroke"></i>'
                 '<i class="jelly-form"></i><i class="softgel-form"></i></div>')
    elif kind in ('texture','size'):
        first,second=map(escape,layout['details'])
        if kind=='texture':
            diagram=(f'<div class="texture-tool"></div><i class="texture-specimen"></i>'
                     f'<span class="texture-press">{first}</span><span class="texture-release">{second}</span>'
                     '<div class="specimen-floor"></div>')
        else:
            diagram=(f'<i class="size-specimen"></i><i class="measure-length"></i><span class="length-name">{first}</span>'
                     f'<i class="measure-width"></i><span class="width-name">{second}</span>')
        text+=(f'<div class="specimen-plate">{diagram}</div>'
               f'<p class="specimen-note">{escape(layout["caption"])}</p>')
    elif kind == 'pack':
        shot = plan['scenes'][index]['evidenceShot']
        details = ''.join('<span>'+escape(word)+'</span>' for word in layout['details'])
        text += (f'<figure class="portrait-pack"><img src="assets/{escape(shot["asset"],quote=True)}" '
                 f'alt="{escape(plan["scenes"][index]["head"],quote=True)}包装"></figure>'
                 f'<div class="portrait-details">{details}</div>'
                 f'<small class="portrait-source">包装资料　{escape(shot["label"])}</small>')
    elif kind == 'workshop':
        text += '<div class="portrait-field"></div><div class="portrait-field-note">'+escape(layout['caption'])+'</div>'
    elif kind == 'sample':
        fields = ''.join('<li>'+escape(word)+'</li>' for word in layout['details'])
        text += (f'<ul class="sample-fields">{fields}</ul>'
                 '<div class="sample-measure" aria-hidden="true"><i class="sample-bracket"></i>'
                 '<i class="sample-pill"></i><div class="sample-ticks"></div></div>'
                 f'<div class="sample-caption">{escape(layout["caption"])}</div>')
    else:
        raise ValueError('未知产品侧写镜头 '+kind)
    return 'portrait-spread portrait-'+kind+' edition-brand-portrait', '', text


def animate(timing, layouts):
    moves = []
    for index, (shot, layout) in enumerate(zip(timing, layouts, strict=True)):
        start, duration = shot['start'], shot['duration']
        base = f'#shot{index} '
        def move(selector, initial, final, at):
            moves.append(f'tl.fromTo("{base}{selector}",{{{initial}}},{{{final}}},{at:.5f});')
        move('.portrait-title', 'y:16', 'y:0,duration:.38,ease:"power2.out"', start)
        if layout['kind'] == 'cover':
            move('.portrait-orbit','scale:.96,rotation:-4','scale:1,rotation:0,duration:1.1,ease:"power2.out"',start)
        elif layout['kind'] == 'texture':
            for at in (start+.42,start+duration*.55):
                move('.texture-tool','y:0','y:111,duration:.85,ease:"power2.inOut"',at)
                move('.texture-specimen','scaleX:1,scaleY:1','scaleX:1.13,scaleY:.72,duration:.55,ease:"power2.inOut"',at+.3)
                move('.texture-tool','y:111','y:0,duration:.7,ease:"sine.out",immediateRender:false',at+1.24)
                move('.texture-specimen','scaleX:1.13,scaleY:.72','scaleX:1,scaleY:1,duration:.65,ease:"back.out(1.25)",immediateRender:false',at+1.24)
        elif layout['kind'] == 'size':
            move('.measure-length','scaleX:.04,opacity:.2','scaleX:1,opacity:1,duration:.9,ease:"power2.out"',start+.35)
            move('.measure-width','scaleY:.05,opacity:.1','scaleY:1,opacity:1,duration:.8,ease:"power2.out"',start+1.05)
        elif layout['kind'] == 'pack':
            move('.portrait-pack img','scale:.95,y:16',f'scale:1.055,y:-12,duration:{duration:.4f},ease:"sine.inOut"',start)
            move('.portrait-details span','x:-24,opacity:0','x:0,opacity:1,stagger:.16,duration:.45,ease:"power2.out"',start+.2)
        elif layout['kind'] == 'sample':
            move('.sample-fields li','x:-28,opacity:.12','x:0,opacity:1,stagger:.55,duration:.43',start+.16)
            move('.sample-bracket','scaleX:.1','scaleX:1,duration:.82,ease:"power2.out"',start+duration*.54)
    return ''.join(moves)
