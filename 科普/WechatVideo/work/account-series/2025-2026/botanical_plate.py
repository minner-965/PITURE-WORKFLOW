"""Build an ingredient field guide from collection images, a reported case and a supplier brief."""
from html import escape
from material import read


def rows(pairs, css):
    entries = ''.join(
        f'<div><dt>{escape(label)}</dt><dd>{escape(value)}</dd></div>'
        for label, value in pairs
    )
    return f'<dl class="{css}">{entries}</dl>'


def specimen_image(scene, css):
    source = scene['evidenceShot']
    return (f'<figure class="{css}"><img src="assets/{escape(source["asset"], quote=True)}" '
            f'alt="{escape(source["label"], quote=True)}"/></figure>')


def scene(plan, index):
    shot = plan['scenes'][index]
    frame = plan['specimenAtlas']['frames'][index]
    tag = 'h1' if index == 0 else 'h2'
    headline = ''.join(f'<span>{escape(line)}</span>' for line in frame['title'])
    body = (f'<div class="bot-topic">{escape(frame["kicker"])}</div>'
            f'<{tag} class="bot-title">{headline}</{tag}>')
    if index == 0:
        body += specimen_image(shot, 'bot-engraving')
        body += (f'<div class="bot-legend"><span>{escape(shot["evidenceShot"]["label"])}</span>'
                 f'<i lang="la">{escape(frame["latin"])}</i></div>')
    elif index == 1:
        body += f'<div class="bot-case"><small>{escape(frame["caseSource"])}</small>'
        body += rows(frame['case'], 'bot-case-facts') + '</div>'
    elif index == 2:
        body += specimen_image(shot, 'bot-field-photo')
        body += f'<div class="bot-photo-label">{escape(shot["evidenceShot"]["label"])}</div>'
        body += rows(frame['questions'], 'bot-questions')
        body += f'<p class="bot-standard">{escape(frame["reference"])}</p>'
    elif index == 3:
        body += (f'<div class="bot-factory-window"><strong>{escape(frame["afterFilm"])}</strong></div>'
                 f'<div class="bot-clip-label"><span>{escape(frame["filmCaption"])}</span>'
                 f'<span>{escape(frame["compareCaption"])}</span></div>')
        body += rows(frame['compare'], 'bot-compare')
    else:
        body += '<div class="bot-handoff">'
        for icon, label in zip(('document', 'destination'), frame['send'], strict=True):
            body += f'<div class="bot-slip"><i class="bot-icon {icon}" aria-hidden="true"></i><b>{escape(label)}</b></div>'
        body += f'</div><p class="bot-next">{escape(frame["next"][0])}<i>→</i>{escape(frame["next"][1])}</p>'
    return f'bot-page bot-{index} edition-botanical-plate', '', body


def animate(scenes, episode):
    clips = read(episode/'素材断点.json').get('clips', [])
    moves = []
    for i, shot in enumerate(scenes):
        start = shot['start']
        def move(target, initial, final, moment):
            moves.append(f'tl.fromTo("#shot{i} .{target}",{{{initial}}},{{{final}}},{moment:.5f});')

        if i == 0:
            move('bot-engraving img', 'scale:1.01', f'scale:1.075,duration:{shot["duration"]:.4f},ease:"sine.out"', start)
        elif i == 1:
            move('bot-case-facts div:last-child dd', 'x:22,opacity:.4', 'x:0,opacity:1,duration:.48,ease:"power2.out"', start + .25)
        elif i == 2:
            move('bot-field-photo img', 'scale:1.11', f'scale:1,duration:{shot["duration"]:.4f},ease:"sine.inOut"', start)
            for row, caption in ((1, -2), (2, -1)):
                moment = shot['captions'][caption]['start']
                move(f'bot-questions div:nth-child({row})', 'x:14,opacity:.65', 'x:0,opacity:1,duration:.38,ease:"sine.out"', moment)
        elif i == 3:
            move('bot-compare div:last-child', 'y:10,opacity:.5', 'y:0,opacity:1,duration:.42', shot['captions'][1]['start'])
            clip_end = max(((clip['startFrame'] + clip['frames']) / 30 for clip in clips if clip['scene'] == i), default=start)
            moves.append(f'tl.set("#shot{i} .bot-clip-label span:first-child",{{visibility:"hidden"}},{clip_end:.5f});')
        else:
            move('bot-slip', 'y:19,opacity:.69', 'y:0,opacity:1,duration:.5,stagger:.14,ease:"power2.out"', start)
            move('bot-next', 'x:-9,opacity:.64', 'x:0,opacity:1,duration:.43', shot['captions'][-1]['start'])
    return ''.join(moves)
