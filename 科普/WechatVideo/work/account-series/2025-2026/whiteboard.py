"""Draw short article comparisons on a shared board, timed to each spoken cue."""
from html import escape

# The underline and measured SVG dash reveal are adapted from HyperFrames'
# marker-highlight registry component. The subject illustrations are drawn for this series.
underline='M 2 7 C 20 4.5, 46 8.5, 66 6 C 80 4.5, 92 7.5, 98 5.5'
illustrations={
    'certificate': ('M44 28 Q89 24 151 27 L183 59 L181 171 Q122 178 45 172 Z','M150 29 L150 60 L179 61','M67 78 Q100 74 151 77 M67 98 L125 98','M70 121 Q97 118 117 122','M129 139 L140 150 L163 121'),
    'inspection': ('M23 85 L73 59 L123 82 L75 108 Z M23 85 L25 136 L73 164 L75 108 M74 162 L119 138','M49 72 L99 97','M107 82 C107 44 167 39 177 73 C191 111 137 135 115 106 C109 99 107 90 107 82 Z','M165 108 L193 145 Q197 151 189 157 L183 158 L154 118'),
    'index': ('M26 55 L82 54 L93 37 L174 38 L177 126','M21 71 L61 72 L72 56 L188 57 L184 143','M21 89 L88 90 L101 72 L198 75 L187 164 Q110 170 29 164 Z','M48 119 Q95 115 143 119 M50 138 L121 137'),
    'label': ('M31 86 L93 32 L174 37 L177 118 L115 173 Z','M139 64 C141 50 161 56 158 69 C155 81 138 77 139 64 Z','M151 55 Q161 17 196 29','M67 104 L113 144 M83 88 L128 129'),
    'chamomile': (
        'M103 179 C102 146 125 111 122 67 M111 142 Q86 147 65 128 M111 137 Q138 141 153 119 M117 114 Q98 108 86 88',
        'M101 140 L89 125 M91 140 L76 137 M87 137 L82 125 M126 134 L134 121 M136 130 L148 127 M102 103 L102 93 M95 101 L84 98',
        'M117 49 C102 26 103 17 111 18 Q122 20 124 46 M125 47 C126 20 142 9 145 21 Q145 33 130 51',
        'M130 49 C152 26 169 28 162 40 Q152 48 135 54 M136 54 Q177 42 173 54 Q165 65 136 60',
        'M136 60 Q169 66 163 77 Q152 82 132 65 M131 66 Q150 86 142 93 Q131 93 124 69',
        'M124 68 Q125 96 114 92 Q107 86 119 68 M116 66 Q94 88 88 81 Q83 71 112 62',
        'M111 59 Q80 70 77 59 Q80 48 111 54 M112 53 Q82 44 87 35 Q97 32 117 49',
        'M110 55 C113 44 129 42 136 53 C143 64 129 72 117 66 Q109 63 110 55 Z',
    ),
}

def drawing(name):
    if not name:
        return ''
    paths=''.join('<path class="wb-stroke" d="'+d+'"/>' for d in illustrations[name])
    return '<svg class="wb-art" viewBox="0 0 220 194" aria-hidden="true">'+paths+'</svg>'

def heading(text,word):
    if not word or word not in text:
        return escape(text)
    before,after=text.split(word,1)
    mark='<svg viewBox="0 0 100 12" preserveAspectRatio="none" aria-hidden="true"><path class="wb-stroke" d="'+underline+'"/></svg>'
    return escape(before)+'<span class="wb-em">'+escape(word)+mark+'</span>'+escape(after)

def panel(spec):
    kind=spec['kind']
    if kind not in ('pair','route','matrix','tabs','check','specimen'):
        raise ValueError('未知白板版式：'+kind)
    title='<div class="wb-topic">'+escape(spec['label'])+'</div>' if spec.get('label') else ''
    cells=[]
    for index,item in enumerate(spec['items']):
        ink=drawing(item.get('icon'))
        if kind=='check':
            ink='<svg class="wb-tick" viewBox="0 0 80 80" aria-hidden="true"><rect x="8" y="9" width="61" height="61" rx="9"/><path class="wb-stroke" d="M18 42 Q23 49 31 55 Q47 34 68 17"/></svg>'
        label='<span class="wb-tag">'+escape(item['tag'])+'</span>'
        cell='<div class="wb-row wb-row-'+str(index)+'">'+ink+'<div class="wb-words">'+label+'<b class="wb-value">'+escape(item['text'])+'</b></div></div>'
        cells.append(cell)
    if kind=='pair' and spec.get('sign'):
        cells.insert(1,'<div class="wb-symbol">'+escape(spec['sign'])+'</div>')
    return '<div class="wb-canvas wb-'+kind+'">'+title+'<div class="wb-content">'+''.join(cells)+'</div></div>'

def animate(scene,spec,timing):
    base='#shot'+str(scene)
    at=timing['start']
    cues=timing['captions']
    commands=[]
    def draw(selector,time,seconds,initial=1):
        commands.append(f'for(const p of document.querySelectorAll("{selector}")){{const n=p.getTotalLength();tl.fromTo(p,{{strokeDasharray:n+" "+n,strokeDashoffset:n*{initial}}},{{strokeDashoffset:0,duration:{seconds},ease:"sine.out"}},{time:.5f});}}')
    draw(base+' .wb-em path',at+.07,.49)
    for i,item in enumerate(spec['items']):
        cue=min(item.get('cue',0),len(cues)-1)
        time=max(at+.08,cues[cue]['start'])+item.get('delay',0)
        target=base+' .wb-row-'+str(i)
        commands.append(f'tl.fromTo("{target} .wb-value",{{y:9,opacity:.58}},{{y:0,opacity:1,duration:.4,ease:"power2.out"}},{time:.5f});')
        draw(target+' .wb-stroke',time,.58,.68 if scene==0 else 1)
    return ''.join(commands)
