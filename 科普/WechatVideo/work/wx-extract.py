from html.parser import HTMLParser
from pathlib import Path
import json
class Article(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth = 0
        self.skip = 0
        self.parts = []
        self.meta = {}
        self.images = []
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'meta' and attrs.get('property','').startswith('og:'):
            self.meta[attrs['property']] = attrs.get('content')
        if attrs.get('id') == 'js_content':
            self.depth = 1
            return
        if not self.depth:
            return
        if tag in ('script', 'style'):
            self.skip += 1
        if tag not in ('area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'):
            self.depth += 1
        if tag == 'br':
            self.parts.append('\n')
        if tag == 'img':
            self.images.append({k: attrs[k] for k in ['alt','data-src','src'] if k in attrs})
    def handle_endtag(self, tag):
        if not self.depth:
            return
        if tag in ('script','style'):
            self.skip -= 1
        if tag in ('p','section','div','li','h1','h2','h3'):
            self.parts.append('\n')
        if tag not in ('area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'):
            self.depth -= 1
    def handle_data(self, data):
        if self.depth and not self.skip:
            self.parts.append(data)
p = Article()
p.feed(Path('work/wx-full.html').read_text(encoding='utf-8'))
article = '\n'.join(line.strip() for line in ''.join(p.parts).splitlines() if line.strip())
Path('work/wx-text.txt').write_text(article, encoding='utf-8')
Path('work/wx-media.json').write_text(json.dumps({'meta':p.meta,'images':p.images},ensure_ascii=False,indent=2),encoding='utf-8')
print({k:v for k,v in p.meta.items() if k not in ('og:url','og:image')})
print(f'{len(article)} chars, {len(p.images)} images')
print(article[:14000])
