"""A holiday delivery schedule told through a mechanical arrivals board."""
from html import escape

from material import read


def flaps(words):
    cells = ''
    for char in words:
        glyph = escape(char, quote=True)
        # Each face clips one half of the same centred glyph at the horizontal hinge.
        cells += (
            '<span class="db-cell">'
            '<span class="db-face db-upper" data-layout-allow-overflow>'
            f'<b class="db-letter" data-layout-allow-occlusion>{glyph}</b></span>'
            '<i class="db-face db-blank" aria-hidden="true"></i>'
            '<span class="db-face db-lower" aria-hidden="true" data-layout-allow-overflow>'
            f'<b class="db-letter" data-glyph="{glyph}"></b></span></span>'
        )
    return f'<span class="db-flaps">{cells}</span>'


def photo(shot, css):
    image = shot['evidenceShot']
    return (f'<figure class="{css}"><img src="assets/{escape(image["asset"], quote=True)}" '
            f'alt="{escape(image["label"], quote=True)}"/></figure>')


def scene(plan, index):
    frame = plan['dispatchBoard']['frames'][index]
    shot = plan['scenes'][index]
    tag = 'h1' if index == 0 else 'h2'
    title = ''.join(f'<span>{escape(line)}</span>' for line in frame['title'])
    heading = (f'<div class="db-topic">{escape(frame["kicker"])}</div>'
               f'<{tag} class="db-title">{title}</{tag}>')
    if index == 0:
        hook = ''.join(f'<span class="db-hook-line">{flaps(line)}</span>' for line in frame['title'])
        body = (photo(shot, 'db-flower-strip') + '<div class="db-hanging-sign">'
                f'<div class="db-topic">{escape(frame["kicker"])}</div><h1 class="db-title">{hook}</h1></div>')
    elif index == 1:
        body = heading + photo(shot, 'db-market-photo')
        delay, loss, window = map(escape, frame['labels'])
        body += (f'<div class="db-effects"><strong>{delay}</strong><i>↘</i>'
                 f'<div><b>{loss}</b><b>{window}</b></div></div>')
    elif index == 2:
        rows = ''.join(
            f'<li><i class="db-signal"></i>{flaps(label)}<span class="db-detail">{escape(detail)}</span></li>'
            for label, detail in frame['steps']
        )
        body = heading + f'<ol class="db-board">{rows}</ol>'
    elif index == 3:
        body = heading + '<div class="db-trays">'
        for count, label in ((1, frame['one']), (2, frame['two'])):
            slots = '<i class="db-hole"></i>' * count
            body += f'<figure><div class="db-insert">{slots}</div><figcaption>{escape(label)}</figcaption></figure>'
        body += (f'</div><div class="db-labelling"><span>{escape(frame["filmLabel"])}</span>'
                 f'<span>礼盒内托俯视</span></div><p class="db-method">{escape(frame["detail"])}</p>')
    else:
        fields = ''.join(f'<div><dt>{escape(label)}</dt><dd>{escape(value)}</dd></div>'
                         for label, value in frame['fields'])
        body = (f'<article class="db-order">{heading}<dl>{fields}</dl>'
                f'<p class="db-result">{escape(frame["outcome"])}</p></article>')
    return f'db-screen db-screen-{index} edition-dispatch-board', '', body


def reveal_groups(scenes, plan):
    frames = plan['dispatchBoard']['frames']
    groups = []
    for i, phrase in enumerate(frames[0]['title']):
        cue = scenes[0]['captions'][i]['start']
        groups.append(dict(label=f'片头第{i+1}行', text=phrase, selector=f'#shot0 .db-hook-line:nth-child({i+1})',
                           start=max(cue, .12), sceneStart=scenes[0]['start']))
    for i, (term, _) in enumerate(frames[2]['steps']):
        groups.append(dict(label=term, text=term, selector=f'#shot2 .db-board li:nth-child({i+1})',
                           start=scenes[2]['captions'][i+1]['start'], sceneStart=scenes[2]['start'], detail=True))
    for group in groups:
        group.update(fold=.285, fall=.295, stagger=.075)
        group['end'] = group['start'] + group['fold'] + group['fall'] + (len(group['text'])-1)*group['stagger']
    return groups


def flip_moves(group):
    moves = []
    for i in range(len(group['text'])):
        cell = f'{group["selector"]} .db-cell:nth-child({i+1})'
        start = group['start'] + i * group['stagger']
        hinge = start + group['fold']
        moves.extend((
            f'tl.set("{cell} .db-upper",{{visibility:"visible"}},{start:.5f});',
            f'tl.fromTo("{cell} .db-blank",{{rotationX:0}},'
            f'{{rotationX:-89.9,duration:{group["fold"]},immediateRender:false,ease:"sine.out"}},{start:.5f});',
            f'tl.set("{cell} .db-blank",{{visibility:"hidden"}},{hinge:.5f});',
            f'tl.set("{cell} .db-lower",{{visibility:"visible"}},{hinge:.5f});',
            f'tl.fromTo("{cell} .db-lower",{{rotationX:89.9}},'
            f'{{rotationX:0,duration:{group["fall"]},immediateRender:false,ease:"sine.inOut"}},{hinge:.5f});',
        ))
    if group.get('detail'):
        row = group['selector']
        note = group['end'] - .12
        moves.extend((
            f'tl.to("{row} .db-signal",{{backgroundColor:"#ffcc60",duration:.14}},{group["start"]:.5f});',
            f'tl.set("{row} .db-detail",{{visibility:"visible"}},{note:.5f});',
            f'tl.fromTo("{row} .db-detail",{{opacity:0}},'
            f'{{opacity:1,duration:.19,immediateRender:false,ease:"sine.out"}},{note:.5f});',
        ))
    return ''.join(moves)


def animate(scenes, episode):
    clips = read(episode/'素材断点.json').get('clips', [])
    groups = reveal_groups(scenes, read(episode/'plan.json'))
    moves = [flip_moves(group) for group in groups]
    for i, shot in enumerate(scenes):
        root = f'#shot{i} '
        at = shot['start']
        captions = shot['captions']

        def tween(selector, before, after, when):
            moves.append(f'tl.fromTo("{root}{selector}",{{{before}}},{{{after}}},{when:.5f});')

        if i == 0:
            tween('.db-flower-strip img', 'scale:1.015', f'scale:1.085,duration:{shot["duration"]:.4f},ease:"sine.out"', at)
        elif i == 1:
            tween('.db-market-photo img', 'scale:1.075', f'scale:1,duration:{shot["duration"]:.4f},ease:"sine.inOut"', at)
            for j, label in ((2, 'first'), (3, 'last')):
                tween(f'.db-effects b:{label}-child', 'x:-18,opacity:.39', 'x:0,opacity:1,duration:.35', captions[j]['start'])
        elif i == 3:
            end = max(((s['startFrame']+s['frames']) / 30 for s in clips if s['scene']==i), default=at)
            moves.append(f'tl.set("{root}.db-labelling span:first-child",{{visibility:"hidden"}},{end:.5f});')
            tween('.db-labelling span:last-child', 'opacity:0', 'opacity:1,duration:.15', end)
            tween('.db-trays figure:last-child .db-hole', 'scale:.75,opacity:.6', 'scale:1,opacity:1,duration:.32,stagger:.1', end)
        elif i == 4:
            tween('.db-order', 'y:30,rotation:-2.2', 'y:0,rotation:0,duration:.46,ease:"power2.out"', at)
            tween('.db-result', 'y:10,opacity:.54', 'y:0,opacity:1,duration:.36', captions[-1]['start'])
    return ''.join(moves)
