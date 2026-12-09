"""从单个 JSON 登记一条新片，保留旧的片号和工艺记录。"""
from pathlib import Path
import sys, shutil
from where import KIT,WORK,read_json,write_json
from prepare import work_lock
from factory_endings import ending_route, valid_ending, default_ending

def validate_company_ending(scr):
    blocks=scr.get("blocks") or []
    if len(blocks)<2 or any(not isinstance(b,list) or not b or any(not isinstance(x,str) or not x.strip() for x in b) for b in blocks):
        raise ValueError("请将正文与公司收尾分成至少两个 blocks")
    topic=scr.get("name", "")+" "+" ".join(x for b in blocks[:-1] for x in b)
    route=ending_route(topic)
    if not valid_ending("".join(blocks[-1]),route):
        raise ValueError("片尾与正文主题不符，请按此方向改写："+default_ending(route))
    return route
def register(path):
    spec=read_json(path)
    c=str(spec['code']);scr=spec['script'];recipe=spec['recipe'];title=spec['title_lines']
    if not (c.isascii() and c.isdigit() and 13<=int(c)<=9999):raise ValueError('新编号从 13 起')
    if len(title)!=2 or not all(isinstance(s,str) and s.strip() for s in title) or ''.join(title)!=scr['name'] or not any(spec['accent_word'] in s for s in title) or not spec['accent_word']:raise ValueError('两行标题应合成片名，包含一个强调词')
    blocks=scr['blocks']
    if not blocks or any(not isinstance(b,list) or not b or any(not isinstance(s,str) or not s.strip() for s in b) for b in blocks):raise ValueError('blocks 请按表演段和字幕短句分组')
    validate_company_ending(scr)
    n=sum(map(len,blocks));stop=spec.get('title_end_cue',2)
    if not 0<stop<n:raise ValueError('标题退出的位置须在实际字幕内')
    media=read_json(WORK/'素材库索引.json')['media']
    selections=recipe['shots']; starts=[r[0] for r in selections]
    if not starts or starts[0]!=0 or starts!=sorted(set(starts)) or starts[-1]>=n:raise ValueError('镜头从字幕 0 开始，按顺序递增')
    for row in selections:
        key=row[1];matches={m['sha256'] for m in media if m['kind']=='video' and m['sha256'].startswith(key)}
        if len(matches)!=1:raise ValueError(f'镜头哈希缺失或不唯一 {key}')
    if not any(m['kind']=='audio' and Path(m['path']).name==recipe['music'] for m in media):raise ValueError('素材库找不到选定配乐')
    for layer in recipe.get('illustrations',[]):
        src=(WORK/'new'/layer['file']).resolve()
        if not src.is_relative_to((WORK/'new').resolve()) or not src.is_file() or any(not 0<=i<n for i in layer['cues']):raise ValueError(f'图示路径或字幕位置有误 {src}')
    ap='new/'+c+'口播.json';bp='new/'+c+'镜头.json'
    with work_lock():
        settings=read_json(WORK/'制作规则.json');cfg=settings['zhenzhen_production'];brand=settings['branding']
        if c in cfg['episodes']:raise ValueError('编号已经使用，请直接编辑已登记的工作稿，或使用新编号')
        write_json(WORK/ap,{c:scr});write_json(WORK/bp,{c:recipe})
        cfg['episodes'].append(c);cfg['series'].append(dict(episodes=[c],scripts=ap,recipes=bp,output_folder='万物荟工厂推广-续作'))
        brand['production_episodes'].append(c);brand['intro_title_end_cue'][c]=stop
        fullfont=WORK/'new/branding-fonts/NotoSerifCJKsc-Black.otf'
        fullfont.parent.mkdir(exist_ok=True)
        if not fullfont.is_file():shutil.copy2(KIT/'tools/typefaces/NotoSerifCJKsc-Black.otf',fullfont)
        brand['layout'][c]={**brand['layout']['10'],'title_lines':title,'accent_word':spec['accent_word'],'title_font':'new/branding-fonts/'+fullfont.name}
        write_json(WORK/'制作规则.json',settings)
    print(f'已登记 {c}。执行 wwh.cmd render {c}')
