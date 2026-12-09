"""A packing demonstration with a folding box, a sample carton and a measuring scoop."""
from html import escape


def tools_for_shot(prefix):
    # Repeated objects have the same proportions when the view moves to the fit test.
    return f'''<defs>
    <linearGradient id="{prefix}-card" x2=".76" y2="1" gradientUnits="objectBoundingBox">
      <stop stop-color="#f4d49a"/><stop offset="1" stop-color="#c89562"/></linearGradient>
    <linearGradient id="{prefix}-mint" x2=".75" y2="1">
      <stop stop-color="#dcf6d8"/><stop offset="1" stop-color="#9ed4b7"/></linearGradient>
    <linearGradient id="{prefix}-bowl" x2="1" y2="1">
      <stop stop-color="#a73e23"/><stop offset=".56" stop-color="#e86f32"/><stop offset="1" stop-color="#ffb16b"/></linearGradient>
    <pattern id="{prefix}-rib" width="9" height="9" patternUnits="userSpaceOnUse" patternTransform="rotate(-25)">
      <path d="M0 0V9" fill="none" stroke="#825431" stroke-width="2" opacity=".48"/></pattern>
    <g id="{prefix}-unit">
      <path d="M0 10 32 -12 260 -12 232 10Z" fill="#e7f8dd" stroke="#3b6658" stroke-width="3"/>
      <path d="M232 10 260 -12 260 128 232 152Z" fill="#70ab91" stroke="#3b6658" stroke-width="3"/>
      <path d="M0 10H232V152H0Z" fill="url(#{prefix}-mint)" stroke="#3b6658" stroke-width="3"/>
      <path d="M11 30H221M12 136H220" stroke="#eef7e8" stroke-width="2"/>
    </g>
    <g id="{prefix}-scoop">
      <path d="M40 -10H174Q191 -10 191 1Q191 13 173 13H40Z" fill="#faa25b" stroke="#9c4b2b" stroke-width="4"/>
      <circle cx="175" cy="1" r="4" fill="#ca703d"/>
      <ellipse cx="0" cy="0" rx="51" ry="47" fill="#ffac68" stroke="#984729" stroke-width="4"/>
      <ellipse cx="-1" cy="1" rx="41" ry="36" fill="url(#{prefix}-bowl)"/>
      <path d="M-30 8Q-21 34 15 31" fill="none" stroke="#ffd4a2" stroke-width="4" stroke-linecap="round"/>
    </g>
    </defs>'''


def tray(prefix):
    return f'''<g class="box-base">
      <path d="M166 196 692 170 770 402 248 455Z" fill="#46283a" opacity=".16" transform="translate(18 26)"/>
      <path d="M179 175H697V439H179Z" fill="#a5724d" stroke="#755138" stroke-width="4"/>
      <path d="M209 204H667V408H209Z" fill="#c79764"/>
      <path d="M179 175 120 101 655 101 697 175Z" fill="url(#{prefix}-card)" stroke="#8a603f" stroke-width="4"/>
      <path d="M179 175 209 204V408L179 439Z" fill="#c28d59"/>
      <path d="M667 204 697 175V439L667 408Z" fill="#b47a4e"/>
      <path d="M179 181 112 240 112 428 179 435Z" fill="#d7a973" stroke="#8c603e" stroke-width="4"/>
      <path d="M699 181 760 213 760 403 699 435Z" fill="#e7bd84" stroke="#8c603e" stroke-width="4"/>
      <path d="M183 440H696L722 506H159Z" fill="url(#{prefix}-card)" stroke="#8c603e" stroke-width="4"/>
      <path d="M187 441H692V451H184Z" fill="url(#{prefix}-rib)"/>
      <path d="M183 174H687M186 436H691" fill="none" stroke="#805637" stroke-width="3" stroke-dasharray="8 7"/>
    </g>'''


def use(prefix,object_id):
    return f'<use href="#{prefix}-{object_id}"/>'


def overhead(prefix):
    return (tray(prefix)+f'<g transform="translate(252 241) rotate(-5)"><g class="bench-carton">{use(prefix,"unit")}</g></g>'
            +f'<g transform="translate(557 345) rotate(-64) scale(.88)"><g class="bench-scoop">{use(prefix,"scoop")}</g></g>')


def fit_test(prefix):
    return f'''<path d="M112 117H738V446H112Z" fill="#cda16e" stroke="#79573c" stroke-width="10"/>
      <path d="M129 137H720V428H129Z" fill="#e2bc88" stroke="#ab8052" stroke-width="4"/>
      <path d="M115 119 56 159V402L111 446M737 119 803 158V404L740 444" fill="#ecca98" stroke="#a17b52" stroke-width="5"/>
      <g transform="translate(193 220) scale(1.20)">{use(prefix,'unit')}</g>
      <g transform="translate(553 222) rotate(113)"><g class="fit-scoop">{use(prefix,'scoop')}</g></g>
      <path class="test-flap" d="M112 119 106 33H744L738 119Z" fill="url(#{prefix}-card)" stroke="#8d6743" stroke-width="4"/>
      <g class="fit-mark"><circle cx="480" cy="398" r="46" fill="none" stroke="#8d3a26" stroke-width="7" stroke-dasharray="14 9"/>
      <path d="M520 371 672 252 672 107" fill="none" stroke="#823322" stroke-width="5"/>
      <text x="676" y="88" text-anchor="end" class="diagram-label">看盒角</text></g>'''


def sample_work(prefix):
    return f'''<g class="sample-net" stroke="#477261" stroke-width="4" stroke-linejoin="round">
       <path d="M87 189H195V120L213 99H311L326 120V189H425V129L437 113H516L527 129V191H561L579 211V337L561 354H526V406L509 426H429V354H327V423L308 444H209L193 423V354H88Z" fill="url(#{prefix}-mint)"/>
       <path d="M96 191H554M97 354H555M194 196V348M326 196V348M426 196V348M526 196V348" stroke="#648c79" fill="none" stroke-width="3" stroke-dasharray="10 8"/>
       </g><text x="315" y="289" text-anchor="middle" class="net-label">样盒</text>
       <g transform="translate(689 177) rotate(90)"><g class="bench-scoop">{use(prefix,'scoop')}</g></g>
       <path d="M778 133V373M764 133H791M764 373H791" fill="none" stroke="#72422c" stroke-width="4"/>
       <text x="694" y="437" text-anchor="middle" class="net-label">量勺长度</text>'''


def routing(prefix):
    return f'''<path d="M205 150V219Q205 252 251 268L390 319Q431 335 431 372V411"
          fill="none" stroke="#a5debb" stroke-width="13" stroke-linecap="round"/>
      <path d="M661 150V219Q661 252 617 268L472 319Q431 335 431 372V411"
          fill="none" stroke="#ff995e" stroke-width="13" stroke-linecap="round"/>
      <g transform="translate(168 54) scale(.48)">{use(prefix,'unit')}</g>
      <g transform="translate(625 95) rotate(-16) scale(.60)">{use(prefix,'scoop')}</g>
      <g fill="#302333" stroke="#a5debb" stroke-width="6"><circle class="route-main" cx="205" cy="185" r="14"/></g>
      <g fill="#302333" stroke="#ff995e" stroke-width="6"><circle class="route-gift" cx="661" cy="185" r="14"/></g>
      <text x="104" y="209" text-anchor="end" class="route-label">主品</text>
      <text x="763" y="209" class="route-label">赠品</text>
      <text x="434" y="225" text-anchor="middle" class="route-label">分类管理</text>
      <g class="route-parcel"><path d="M356 417 429 385 512 413 438 449Z" fill="#f5cf92"/>
      <path d="M356 417 438 449V513L356 480Z" fill="#bd895c"/>
      <path d="M438 449 512 413V480L438 513Z" fill="#d8a76e"/>
      <path d="M395 398 471 430 486 423 412 391Z" fill="#fce4b3"/></g>'''


def picture(index,interior,kind):
    prefix=f'pack{index}'
    return (f'<svg class="bench-illustration {kind}" viewBox="0 0 866 548" aria-hidden="true">'
            +tools_for_shot(prefix)+interior(prefix)+'</svg>')


def scene(plan,index):
    config=plan['packingBench']
    tag='h1' if index==0 else 'h2'
    title=''.join('<span>'+escape(line)+'</span>' for line in config['headlines'][index])
    body=f'<div class="bench-kicker">{escape(config["eyebrows"][index])}</div><{tag} class="bench-title">{title}</{tag}>'
    if index==0:
        body+=picture(index,overhead,'opening-tray')+'<div class="bench-key"><b>粉剂样盒</b><i></i><strong>国产赠勺</strong></div>'
    elif index==1:
        body+=picture(index,fit_test,'fit-tray')+'<div class="bench-under">箱盖合上时，看看盒角有没有受压</div>'
    elif index==2:
        body+=picture(index,routing,'route-tray')+'<div class="bench-condition">符合条件的企业可申请试点</div>'
    elif index==3:
        body+='<div class="bench-window">'+picture(index,sample_work,'inset-tray')+'</div>'
        body+='<div class="bench-film-note"><span class="live-note">万物荟工厂实拍 · 混料工序</span><span class="sample-note">包装打样 · 核对样盒和赠勺的尺寸</span></div>'
    else:
        asset=plan['scenes'][index].get('selectedPhoto')
        if asset!=config['photo']:
            raise ValueError('请先选定并复核本集的粉剂样盒与量勺合照。')
        body+=f'<div class="bench-photo"><img src="assets/{escape(asset,quote=True)}" alt="样盒与量勺搭配举例"/></div>'
        body+='<div class="spec-details"><span>每盒装几袋</span><span>赠勺有多长</span></div>'
    return (f'bench-page bench-{index} edition-packing-bench','',body)


def animate(scenes,config):
    moves=[]
    for i,shot in enumerate(scenes):
        start=shot['start']
        def tween(selector,begin,end,at):
            moves.append(f'tl.fromTo("#shot{i} .{selector}",{{{begin}}},{{{end}}},{at:.5f});')
        tween('bench-title','y:9','y:0,duration:.25,ease:"power2.out"',start)
        if i==0:
            tween('bench-carton','x:-62,y:-48','x:0,y:0,duration:.68,ease:"power2.out"',start+.06)
            tween('bench-scoop','x:66,y:45','x:0,y:0,duration:.60,ease:"back.out(1.08)"',start+.18)
        elif i==1:
            tween('fit-mark','opacity:.25','opacity:1,duration:.40',start+.12)
            at=shot['captions'][-1]['start']
            tween('fit-scoop','attr:{transform:"rotate(0)"}','attr:{transform:"rotate(-20)"},duration:.68,ease:"sine.inOut"',at)
            tween('test-flap','scaleY:1,transformOrigin:"50% 100%"','scaleY:-.62,duration:.55,ease:"sine.inOut"',at+.82)
        elif i==2:
            at=shot['captions'][-1]['start']
            for name,side in [('route-main',1),('route-gift',-1)]:
                tween(name,'x:0,y:0',f'x:{side*225},y:186,duration:.8,ease:"power2.inOut"',at+.45)
            tween('route-parcel','y:8,opacity:.65','y:0,opacity:1,duration:.42',at+1.03)
        elif i==3:
            at=start+config['clipFrames']/30
            moves.append(f'tl.set("#shot{i} .live-note",{{visibility:"hidden"}},{at:.5f});')
            moves.append(f'tl.set("#shot{i} .sample-note",{{visibility:"visible"}},{at:.5f});')
            tween('bench-scoop','y:38,x:25','x:0,y:0,duration:.5',at)
        else:
            tween('bench-photo','y:12','y:0,duration:.45,ease:"power2.out"',start)
            tween('spec-details','y:9','y:0,duration:.44',start+.22)
    return ''.join(moves)
