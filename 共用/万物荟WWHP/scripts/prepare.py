from pathlib import Path
import os, shutil, msvcrt, sys
from contextlib import contextmanager
from where import KIT,RUN,WORK,SOURCE,read_json,write_json,owned_media_root
@contextmanager
def work_lock():
    RUN.mkdir(parents=True,exist_ok=True)
    with (RUN/'.preparing.lock').open('a+b') as f:
        if not f.tell(): f.write(b'1'); f.flush()
        f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_LOCK,1)
        try: yield
        finally: f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
def remap(item, pairs):
    if isinstance(item,dict): return {k:remap(v,pairs) for k,v in item.items()}
    if isinstance(item,list): return [remap(v,pairs) for v in item]
    if isinstance(item,str):
        value=item.replace('\\','/')
        for old,new in pairs:
            if value.casefold()==old.casefold() or value.casefold().startswith(old.casefold()+'/'):
                return str(new / value[len(old):].lstrip('/'))
    return item
def copy_new(src,dst):
    dst.parent.mkdir(parents=True,exist_ok=True)
    if not dst.exists():shutil.copy2(src,dst)
def patch(file,before,after):
    data=file.read_text('utf-8-sig')
    if after in data: return
    if before not in data: raise ValueError(f'未识别的脚本版本 {file.name}: {before}')
    file.write_text(data.replace(before,after),'utf8')
def sync_voice():
    """Refresh voice routing in an already relocated work tree without touching media or music."""
    for relative in ('record.py', 'produce_final.py', 'episode_voice.py', 'new/record_zhenzhen.py',
                     'q8_timeline.py', 'fresh_cut.py', 'episode_production.py', 'brand_preview.py'):
        source, target = SOURCE/relative, WORK/relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.is_file() or source.read_bytes() != target.read_bytes():
            shutil.copy2(source, target)
    source_brief=(SOURCE/'brief.py').read_text('utf-8-sig')
    target_brief=(WORK/'brief.py').read_text('utf-8-sig')
    start='def zhenzhen_batch(code, rules):'; end='\n# Each inner block'
    updated=target_brief[:target_brief.index(start)]+source_brief[source_brief.index(start):source_brief.index(end)]+target_brief[target_brief.index(end):]
    if updated != target_brief:
        (WORK/'brief.py').write_text(updated, encoding='utf8')
    current = read_json(WORK/'制作规则.json')
    before = __import__('copy').deepcopy(current)
    authority = read_json(SOURCE/'制作规则.json')
    current['voice'] = authority['voice']
    current.get('zhenzhen_production', {}).pop('voice', None)
    for series in current.get('zhenzhen_production', {}).get('series', []):
        series.pop('voice', None)
    current.get('new_production', {}).pop('voice_preview_episodes', None)
    if current != before:
        write_json(WORK/'制作规则.json', current)

def setup():
    with work_lock():
        copy_new(KIT/'example/交付记录模板.md',RUN/'交付记录.md')
        marker=RUN/'locations.json'; prev=read_json(marker) if marker.exists() else {}
        if prev=={'kit':str(KIT),'run':str(RUN),'revision':3}:
            sync_voice()
            return
        if not (RUN/'.copied').is_file():
            shutil.copytree(SOURCE,WORK,dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__'))
            shutil.copytree(KIT/'factory/outputs',RUN/'factory/outputs',dirs_exist_ok=True)
            for area in ['voicestudio','trial']:
                for py in (KIT/f'factory/work/{area}').glob('*.py'):copy_new(py,WORK.parent/area/py.name)
            picks=KIT/'factory/work/trial/picks/index.json'
            if picks.exists():copy_new(picks,WORK.parent/'trial/picks/index.json')
            (RUN/'.copied').write_text('1','ascii')
        old='C:/Users/Administrator/Documents/Codex/'
        mappings=[(old+'2026-11-23/https-github-com-roshangh-mixcut-windows',RUN/'factory'),('E:/素材共享',KIT/'media'),(old+'2026-11-24/she/outputs',KIT/'openings/outputs')]
        if prev.get('kit'):
            mappings=[(Path(prev['run']).as_posix(),RUN),(Path(prev['kit']).as_posix(),KIT)]+mappings
        for path in (WORK.parent).rglob('*.json'):
            try: data=read_json(path)
            except (UnicodeError,ValueError): continue
            revised=remap(data,mappings)
            if revised!=data:write_json(path,revised)
        rules=read_json(WORK/'制作规则.json')
        media_root=owned_media_root()
        rules['media_roots']=[str(media_root),str(KIT/'openings/outputs')]
        rules['branding']['logo_file']=str(media_root/'素材库/公司商标/萬物薈-香港製造-组合商标-透明.png')
        write_json(WORK/'制作规则.json',rules)
        brief=WORK/'brief.py'
        old_library="from where import KIT\nLIB = KIT / 'media/素材库'"
        before=old_library if old_library in brief.read_text('utf-8-sig') else "LIB = Path('E:/素材共享/素材库')"
        patch(brief,before,"from where import owned_media_root\nLIB = owned_media_root() / '素材库'")
        patch(WORK/'graphics.py',"'C:/Windows/Fonts/'+('msyhbd.ttc' if bold else 'msyh.ttc')","str(__import__('where').KIT/'tools/fonts'/('msyhbd.ttc' if bold else 'msyh.ttc'))")
        patch(WORK/'media_index.py',"Path(os.environ['LOCALAPPDATA']) / 'Programs/MixCut/bin'","__import__('where').KIT / 'tools/MixCut/bin'")
        patch(WORK/'media_index.py',"Path.home()/'Documents/Codex/2026-11-24/h/work/account-series/2025-2026/素材索引/library.json'","__import__('where').KIT / 'tools/legacy/library.json'")
        patch(WORK/'sound.py','from finish import asr_many','from portable_asr import asr_many')
        sync_voice()
        write_json(marker,{'kit':str(KIT),'run':str(RUN),'revision':3})
