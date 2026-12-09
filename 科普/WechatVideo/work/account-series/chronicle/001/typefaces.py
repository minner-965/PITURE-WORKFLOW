from html import unescape
from pathlib import Path
import re
import shutil
import sys
from fontTools import subset
from fontTools.ttLib import TTFont

ep=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else Path(__file__).resolve().parent
fonts=ep/'film/assets/fonts'
fonts.mkdir(parents=True,exist_ok=True)
page=(ep/'film/index.html').read_text('utf8')
visible=unescape(re.sub(r'<[^>]+>','',''.join(re.findall(r'<main.*?</main>',page,re.S))))
chars=''.join(sorted(set(visible+'0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz /·×，。？！、：年月日')))
work=ep.parents[2]
for role in ['Sans','Serif']:
    source=work/'revision-tools/typefaces'/('Noto'+role+'CJKsc-Bold.otf')
    target=fonts/(role.lower()+'.woff2')
    pending=target.with_suffix('.building')
    with TTFont(source) as font:
        subsetter=subset.Subsetter()
        subsetter.populate(text=chars)
        subsetter.subset(font)
        font.flavor='woff2'
        font.save(pending)
    pending.replace(target)
    shutil.copyfile(source.parent/('OFL-'+role+'.txt'),fonts/('OFL-'+role+'.txt'))
