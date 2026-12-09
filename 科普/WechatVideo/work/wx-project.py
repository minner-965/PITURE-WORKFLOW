from pathlib import Path
import re
from urllib.parse import urlencode
from urllib.request import Request, urlopen

root = Path('work/wx-video')
file = root / 'index.html'
html = file.read_text(encoding='utf-8-sig')
font_dir = root / 'assets/fonts'
font_dir.mkdir(exist_ok=True)
query = urlencode({'family':'Noto Sans SC:wght@400..900','text':''.join(sorted(set(c for c in html if ord(c)>127)))+'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789 ?.-'})
headers = {'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36'}
with urlopen(Request('https://fonts.googleapis.com/css2?'+query,headers=headers),timeout=18) as res:
    css = res.read().decode()
font_url = re.search(r'url\((https://fonts\.gstatic\.com/[^)]+)\)',css)[1]
with urlopen(Request(font_url,headers=headers),timeout=18) as res:
    (font_dir / 'noto-sans-sc.woff2').write_bytes(res.read())
with urlopen('https://raw.githubusercontent.com/google/fonts/main/ofl/notosanssc/OFL.txt',timeout=15) as res:
    (font_dir / 'OFL.txt').write_bytes(res.read())

html = html.replace('<style>', '<style>\n@font-face{font-family:"Noto Sans SC";src:url("assets/fonts/noto-sans-sc.woff2") format("woff2");font-weight:400 900;font-display:block}',1)
html = html.replace('"Microsoft YaHei",sans-serif','"Noto Sans SC",sans-serif').replace(' data-var-text="hook"','')
subdir = root / 'compositions'
subdir.mkdir(exist_ok=True)
anchors = {'routes':[.8,4.0], 'warehouse':[.85,2.65,3.3], 'origin':[1.35,4.35], 'close':[.75,1.7,2.7]}
hook_js = html[html.index('tl.fromTo(".bottle"'):html.index('const beats')]
def subcomp(match):
    name,start,hold,content = match.groups()
    if name == 'hook':
        js = re.sub(r'([\(,])"([.][\w-]+)"', lambda m:m[1]+'"#'+name+' '+m[2]+'"',hook_js)
    else:
        js = f'tl.fromTo("#%s h2",{{opacity:0,y:18}},{{opacity:1,y:0,duration:.36,ease:"power2.out"}},0);\n' % name
        for i,at in enumerate(anchors[name],1):
            js += f'tl.fromTo(document.querySelectorAll("#{name} .reveal")[{i-1}],{{opacity:0,y:23}},{{opacity:1,y:0,duration:.38,ease:"power2.out"}},{at});\n'
    sub = f'''<template>
  <div id="root" data-composition-id="{name}" data-width="1080" data-height="1920">
    <section id="{name}-scene" class="scene">{content}
    </section>
  </div>
  <script>
  (() => {{
    const tl = gsap.timeline({{paused:true}});
    {js.replace('#'+name+' ', '#'+name+'-scene ')}
    window.__timelines = window.__timelines || {{}};
    window.__timelines.{name} = tl;
  }})();
  </script>
</template>
'''
    (subdir / f'{name}.html').write_text(sub,encoding='utf-8')
    return f'<div id="{name}" class="clip" data-composition-id="{name}" data-composition-src="compositions/{name}.html" data-start="{start}" data-duration="{hold}" data-track-index="0" data-track-kind="graphics" data-width="1080" data-height="1920"></div>'
html,n = re.subn(r'<section id="([a-z]+)" class="scene clip" data-start="([\d.]+)" data-duration="([\d.]+)"[^>]*>(.*?)</section>',subcomp,html,flags=re.S)
assert n == 5,n
html = html[:html.index('tl.fromTo(".bottle"')] + html[html.index('window.__timelines='):]
file.write_text(html,encoding='utf-8')

