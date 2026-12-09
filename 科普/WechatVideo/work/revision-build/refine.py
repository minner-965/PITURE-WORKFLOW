from pathlib import Path
p=Path('work/wx-redesign/index.html')
css=Path('work/revision-build/film.css')
for path in [p,css]:
    text=path.read_text(encoding='utf-8-sig')
    text=text.replace('font-size:27px; line-height:1.35','font-size:30px; line-height:1.35')
    text=text.replace('font-size:26px; font-weight:550','font-size:30px; font-weight:550')
    text=text.replace('.station { width:136px;', '.station { width:204px;')
    text=text.replace('.axis { position:absolute; left:50px; right:50px;', '.axis { position:absolute; left:102px; right:102px;')
    text=text.replace('.criterion+ .criterion {', '.criterion .accent { display:block; background:var(--clay); width:76px; height:4px; margin:20px auto 0; transform-origin:center; }\n.criterion+ .criterion {')
    path.write_text(text,encoding='utf-8')
path=Path('work/wx-redesign/compositions/origin.html')
s=path.read_text(encoding='utf-8')
s=s.replace('做了哪些关键加工</small>','做了哪些关键加工</small><i class="accent" aria-hidden="true"></i>')
s=s.replace('加工带来多少增值</small>','加工带来多少增值</small><i class="accent" aria-hidden="true"></i>')
s=s.replace('    window.__timelines=','''tl.fromTo("#origin-page .criterion:first-child .accent",{scaleX:0},{scaleX:1,duration:.8,ease:"power2.inOut"},8.0);
tl.fromTo("#origin-page .criterion:last-child .accent",{scaleX:0},{scaleX:1,duration:.8,ease:"power2.inOut"},9.85);
    window.__timelines=''')
path.write_text(s,encoding='utf-8')

