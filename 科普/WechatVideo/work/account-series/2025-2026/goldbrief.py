"""Dark editorial graphics with an original product still and timed source excerpts."""
from html import escape
from pathlib import Path

def heading(lines):
    return ''.join('<span class="gold-line">'+escape(line)+'</span>' for line in lines)

def default_scene(plan,index):
    scenes=plan['scenes']
    sheet=plan.get('factSheet')
    scene=scenes[index]
    if scene.get('photo'):
        return dict(kind='hero',asset=scene['photo'],label=scene['focus'])
    if scene.get('route'):
        return dict(kind='timeline',rows=scene['route'],label=scene['focus'])
    if sheet and index<=max(field['reveal'] for field in sheet['fields']):
        return dict(kind='steps',label=sheet['title'],rows=[
            (field['term'],field['value'] if index>=field['reveal'] else field['question'])
            for field in sheet['fields'][:3]])
    if index==1:
        layout={'政策时间线':'timeline','案例复盘':'timeline','办事流程':'steps'}.get(plan['genre'],'columns')
        return dict(kind=layout,rows=[(entry['focus'],entry['note']) for entry in scenes[1:3]])
    if index in (2,3) and scene.get('quote') and not plan.get('publicBrand'):
        quote=scene['quote']
        return dict(kind='excerpt',label='原文节选',excerpt=quote,word=scene['focus'] if scene['focus'] in quote else '',note=scene['note'])
    return dict(kind='statement',term=scene['focus'],note=scene['note'])

def panel(ep,spec):
    kind=spec['kind']
    caption='<div class="gold-label">'+escape(spec['label'])+'</div>' if spec.get('label') else ''
    if kind=='hero':
        asset=spec['asset']
        if Path(asset).name!=asset or not (ep/'film'/'assets'/asset).is_file():
            raise ValueError('本集主体图片不存在：'+asset)
        body=('<div class="gold-orbit" aria-hidden="true"></div><img class="gold-object" src="assets/'+
              escape(asset,quote=True)+'" alt="">'+caption)
    elif kind=='excerpt':
        quote=escape(spec['excerpt'])
        if spec['word']:
            surrounding=spec['excerpt'].split(spec['word'],1)
            if len(surrounding)!=2: raise ValueError('引文中缺少高亮词')
            quote=escape(surrounding[0])+'<mark>'+escape(spec['word'])+'</mark>'+escape(surrounding[1])
        body=caption+'<blockquote>'+quote+'</blockquote><div class="gold-interpretation">'+escape(spec['note'])+'</div>'
    elif kind=='reconcile':
        drawing=('<svg class="gold-match-art" viewBox="0 0 860 325" aria-hidden="true">'
                 '<g class="match-ledger"><path d="M59 34h158l27 28v190H59z" fill="#203e53"/><path d="M217 34v31h27 M86 94h118 M86 131h85 M86 169h104 M86 207h63"/></g>'
                 '<g class="match-box"><path d="M616 102l81-41 88 39-86 44z" fill="#b88c4c"/><path d="M616 102v108l82 52 1-118z" fill="#8f693f"/><path d="M699 144l86-44v112l-87 50z" fill="#6f5135"/><path d="M649 85l90 41v27"/></g>'
                 '<path class="match-guide" d="M270 149h320" stroke-dasharray="6 11"/><circle class="match-a" cx="293" cy="149" r="12"/><circle class="match-b" cx="570" cy="149" r="12"/>'
                 '<path class="match-check" d="M401 152l20 21 43-51" fill="none"/></svg>')
        body=caption+drawing+'<div class="gold-match-labels"><b>账册记录</b><b>仓内实物</b></div><div class="gold-interpretation">'+escape(spec['note'])+'</div>'
    elif kind in ('columns','steps','timeline'):
        cells=''.join('<div class="gold-cell"><span>'+escape(term)+'</span><b>'+escape(value)+'</b></div>' for term,value in spec['rows'])
        body=caption+'<div class="gold-cells">'+cells+'</div>'
    elif kind=='statement':
        body=caption+'<strong class="gold-final">'+escape(spec['term'])+'</strong><div class="gold-interpretation">'+escape(spec['note'])+'</div>'
    else:
        raise ValueError('未定义深蓝金分镜：'+kind)
    return '<div class="gold-stage gold-'+kind+'">'+body+'</div>'

def animate(index,spec,scene):
    root='#shot'+str(index)
    start=scene['start']
    cues=scene['captions']
    commands=[]
    def tween(selector,initial,end,at):
        commands.append(f'tl.fromTo("{root} {selector}",{{{initial}}},{{{end}}},{at:.5f});')
    if spec['kind']=='hero':
        tween('.gold-object','scale:.9,rotation:-3,y:13','scale:1.018,rotation:.5,y:0,duration:'+str(min(1.6,scene['duration']-.1))+',ease:"power2.out"',start)
        tween('.gold-orbit','scaleX:.68,opacity:.55','scaleX:1,opacity:1,duration:.55',start+.07)
    elif spec['kind']=='excerpt' and spec.get('word'):
        cue=cues[min(spec.get('cue',0),len(cues)-1)]['start']
        tween('mark','backgroundColor:"rgba(239,188,97,0.12)"','backgroundColor:"rgba(239,188,97,1)",color:"#102031",duration:.48,ease:"sine.out"',cue+.1)
    elif spec['kind']=='excerpt':
        tween('blockquote','y:12,opacity:.75','y:0,opacity:1,duration:.5,ease:"sine.out"',start+.08)
    elif spec['kind']=='reconcile':
        moment=cues[min(1,len(cues)-1)]['start']
        tween('.match-a','x:0','x:116,duration:.7,ease:"power2.inOut"',moment)
        tween('.match-b','x:0','x:-117,duration:.7,ease:"power2.inOut"',moment)
        tween('.match-check','opacity:0','opacity:1,duration:.3',moment+.66)
    elif spec['kind'] in ('columns','steps','timeline'):
        for i,_ in enumerate(spec['rows']):
            positions=spec.get('cues',[])
            cue=positions[i] if i<len(positions) else i
            moment=cues[min(cue,len(cues)-1)]['start']
            tween(f'.gold-cell:nth-child({i+1})','y:13,opacity:.62','y:0,opacity:1,duration:.5,ease:"power2.out"',moment+.08+i*.08)
    else:
        tween('.gold-final','y:16,opacity:.74','y:0,opacity:1,duration:.5,ease:"power2.out"',start+.1)
    if spec['kind'] in ('excerpt','statement','reconcile') and len(cues)>1:
        tween('.gold-interpretation','y:12,opacity:.08','y:0,opacity:1,duration:.58,ease:"power2.out"',cues[-1]['start']+.06)
    return ''.join(commands)
