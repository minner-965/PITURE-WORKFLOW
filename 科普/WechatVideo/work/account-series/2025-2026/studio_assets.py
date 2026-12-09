"""Read the shared footage library; keep its index, contact prints and shot choices locally."""
import concurrent.futures
import hashlib
import json
import time
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from PIL import Image, ImageDraw, ImageOps
from material import series_rules

scope=Path(__file__).resolve().parent
library=Path(series_rules['素材']['共享目录'])
cache=scope/'素材索引'
ff=scope.parents[1]/'hyperframes-tools/ffmpeg/bin/ffmpeg.exe'
formats={'.mp4','.mov','.mkv','.m4v','.jpg','.jpeg','.webp','.png'}
photos={'.jpg','.jpeg','.webp','.png'}
factory_folders={'万物荟素材库','万物荟工厂'}

def is_factory_file(path):
    return bool(factory_folders.intersection(Path(path).parts))

def load(path,default):
    return json.loads(path.read_text('utf-8-sig')) if path.exists() else default

def save(path,data):
    with tempfile.NamedTemporaryFile(mode='w',suffix='.tmp',dir=path.parent,encoding='utf8',delete=False) as out:
        temp=Path(out.name)
        json.dump(data,out,ensure_ascii=False,indent=2)
    try:temp.replace(path)
    finally:temp.unlink(missing_ok=True)

def scan():
    cache.mkdir(exist_ok=True)
    items={}
    if not library.is_dir():
        return {}
    for p in sorted(library.rglob('*')):
        if p.suffix.lower() not in formats or not p.is_file(): continue
        rel=p.relative_to(library).as_posix()
        # Keep existing selections and deduplication IDs when the shared factory folder is renamed.
        identity='/'.join('万物荟素材库' if part in factory_folders else part for part in p.relative_to(library).parts)
        key=hashlib.sha256(identity.encode('utf8')).hexdigest()[:12]
        try:
            st=p.stat()
        except FileNotFoundError:
            continue
        items[key]={'path':rel,'size':st.st_size,'mtime':st.st_mtime_ns}
    save(cache/'library.json',items)
    return items

def extract(path,at,target,filter_expr):
    cmd=[str(ff),'-v','error','-y','-threads','1']
    if path.suffix.lower() not in photos:
        cmd+=['-ss',str(at)]
    subprocess.run([*cmd,'-i',str(path),'-an','-frames:v','1','-vf',filter_expr,'-threads','1',str(target)],check=True,capture_output=True,timeout=45)

def contact():
    if not library.is_dir():raise FileNotFoundError(library)
    items=scan()
    tag_file=scope/'素材选用.json'
    rules=load(tag_file,{})
    if '已看片' in rules:
        live_tags={key:data for key,data in rules['已看片'].items() if key in items}
        if len(live_tags)!=len(rules['已看片']):
            rules['已看片']=live_tags
            save(tag_file,rules)
    target=cache/'thumbs'
    target.mkdir(exist_ok=True)
    def snapshot(entry):
        key,v=entry
        p=library/v['path']
        out=target/(key+'.jpg')
        if not out.is_file() or not out.stat().st_size or out.stat().st_mtime_ns<v['mtime']:
            for at in (1.2,.1,0):
                try:
                    extract(p,at,out,'scale=190:145:force_original_aspect_ratio=decrease')
                    if out.exists() and out.stat().st_size:break
                except (subprocess.SubprocessError,OSError):pass
        return key
    groups={}
    for key,v in items.items():
        parts=Path(v['path']).parts
        family=parts[2] if len(parts)>3 and parts[1] in factory_folders else parts[1]
        groups.setdefault(family,[]).append((key,v))
    first=['合作画面（剪辑','海运港口（剪辑','10.12工厂视频素材','工厂竖屏素材','横屏剪辑素材','工厂制造（剪辑']
    live_sheets=set()
    for family in sorted(groups,key=lambda g:first.index(g) if g in first else len(first)):
        values=groups[family]
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(snapshot,values))
        for i in range(0,len(values),24):
            batch=values[i:i+24]
            sheet=Image.new('RGB',(960,((len(batch)+5)//6)*152),'#27302e')
            draw=ImageDraw.Draw(sheet)
            for j,(key,v) in enumerate(batch):
                x=(j%6)*160;y=(j//6)*152
                thumb=target/(key+'.jpg')
                if thumb.exists() and thumb.stat().st_size:
                    with Image.open(thumb) as im:
                        im=ImageOps.contain(im,(156,130));sheet.paste(im,(x+(160-im.width)//2,y))
                draw.text((x+10,y+130),key,fill='white')
            filename=family+'-'+str(i//24+1)+'.jpg'
            live_sheets.add(filename)
            sheet.save(cache/filename,quality=88)
    for old in target.glob('*.jpg'):
        if re.fullmatch(r'[0-9a-f]{12}',old.stem) and old.stem not in items:old.unlink()
    for old in cache.glob('*.jpg'):
        if re.fullmatch(r'.+-[0-9]+\.jpg',old.name) and old.name not in live_sheets:old.unlink()

def asset_frame(source,at,destination):
    destination.parent.mkdir(parents=True,exist_ok=True)
    raw=destination.with_suffix('.raw.jpg')
    extract(source,at,raw,'scale=1440:1440:force_original_aspect_ratio=decrease')
    try:
        with Image.open(raw) as im:
            frame=im.convert('RGB')
        # Several edited clips contain a landscape frame inside black portrait mattes.
        mask=frame.convert('L').point(lambda value:255 if value>30 else 0)
        box=mask.getbbox()
        if box and box[2]-box[0]>frame.width*.35 and box[3]-box[1]>frame.height*.23:
            frame=frame.crop(box)
        frame.save(destination,quality=94,subsampling=0)
        pixels=list(ImageOps.grayscale(frame).resize((9,8)).getdata())
        dhash=sum((pixels[row*9+col]>pixels[row*9+col+1])<<(row*8+col) for row in range(8) for col in range(8))
        return f'{dhash:016x}'
    finally:
        raw.unlink(missing_ok=True)

def recent_checkpoints(ep):
    queue=load(scope/'公众号制作队列.json',{})
    rows=sorted(((r.get('累计成片序号',0),('white' if account=='跨境白皮书' else 'inspection')+f"-{r['序号']:03}") for account,group in queue.items() for r in group.get('文章',[]) if r.get('状态') in ('已出片','初版已清理') and r.get('累计成片序号')),reverse=True)
    names={name for _,name in rows[:20]}
    ledger=load(scope/'素材近期记录.json',{})
    for item in ledger.get('episodes',[])[-20:]:
        if item.get('status')=='制作中' and time.time()-item.get('updated',0)<21600:
            path=Path(item.get('episode',''))
            if path.parent.resolve()==scope.resolve():names.add(path.name)
    return [scope/name/'素材断点.json' for name in names if (scope/name/'素材断点.json').is_file() and (scope/name).resolve()!=ep.resolve()]

def apply(ep,plan):
    checkpoint=ep/'素材断点.json'
    items=scan()
    rules=load(scope/'素材选用.json',{})
    tags={k:v for k,v in rules.get('已看片',{}).items() if k in items}
    selections=rules.get('指定镜头',{})
    manual=selections.get(ep.name,{})
    fallback=load(ep/'备选画面.json',{}).get('shots',[])
    evidence=load(ep/'依据镜头.json',{}).get('shots',[])
    allowed=None
    if plan.get('publicBrand'):
        from brand_editor import reviewed_keys
        allowed=reviewed_keys(plan,tags,'reviewedStills')
        fallback=[s for s in fallback if s.get('brandUse') in ('通用无品牌','万物荟自有')]
        evidence=[s for s in evidence if s.get('brandUse') in ('通用无品牌','万物荟自有')]
    subjects={shot['scene']:shot['searchTerms'] for shot in fallback if shot.get('searchTerms')}
    documents={shot['scene']:shot for shot in evidence}
    used=set()
    similarities=[]
    recent_hashes=set()
    sys.path.insert(0,str(scope.parents[2]/'_kit'))
    from material_audit import source_group
    used_groups=set()
    # Shared with file-based single productions and explicit custom deliveries.
    ledger=load(scope/'素材近期记录.json',{})
    entries=[x for x in ledger.get('episodes',[]) if x.get('status')!='制作中' or time.time()-x.get('updated',0)<21600]
    for entry in entries[-20:]:
        if entry.get('episode')==str(ep.resolve()):continue
        for shot in entry.get('shots',[]):
            if shot.get('exception'):continue
            if shot.get('sha256'):recent_hashes.add(shot['sha256'])
            group=shot.get('group') or source_group(shot.get('source',''))
            if group:used_groups.add(group)
            similarities.extend(shot.get('fingerprints',[]))
            identity=shot.get('identity','')
            for key,item in items.items():
                if identity and __import__('os').path.normcase(str((library/item['path']).resolve()))==identity:used.add(key)
    for manifest in recent_checkpoints(ep):
        info=load(manifest,{})
        for shot in info.get('shots',[])+info.get('clips',[]):
            used.add(shot['key'])
            old=Path(shot.get('path',''))
            if old.is_file():
                with old.open('rb') as stream:recent_hashes.add(hashlib.file_digest(stream,'sha256').hexdigest())
            group=source_group(shot.get('path',''))
            if group:used_groups.add(group)
            if shot.get('dhash'):similarities.append(shot['dhash'])
    prior=load(checkpoint,{})
    previous={s['scene']:s for s in prior.get('shots',[])} if prior.get('source')==plan['source'] else {}
    selected=[]
    opportunities=[]
    for index,sc in enumerate(plan['scenes']):
        if index in documents:
            doc=documents[index]
            if Path(doc['asset']).name!=doc['asset'] or not (ep/'film/assets'/doc['asset']).is_file():
                raise FileNotFoundError('本集引证截图片段未就绪：'+doc['asset'])
            sc['evidenceShot']=doc
            continue
        terms=sc['head']+' '+sc['focus']+' '+sc['note']+' '+sc['voice']
        choices=[]
        if str(index) in manual and manual[str(index)] in items:
            choices=[(1000,manual[str(index)])]
        elif ep.name in selections and str(index) not in manual:
            continue
        elif index in previous and previous[index]['key'] in items:
            choices=[(100,previous[index]['key'])]
        else:
            for key,meta in tags.items():
                if meta.get('context') and not any(c in plan['originalTitle']+' '+terms for c in meta['context']):continue
                score=sum(2 for t in meta['terms'] if t in terms)
                if score:
                    if sc.get('evidenceKind')=='company' and key in items and is_factory_file(items[key]['path']):
                        score+=4
                    choices.append((score,key))
            # Descriptive filenames added later are searchable immediately.
            for key,item in items.items():
                stem=Path(item['path']).stem
                if 2<=len(stem)<=15 and re.search(r'[\u4e00-\u9fff]{2}',stem) and stem in terms:
                    choices.append((3,key))
                if sc.get('evidenceKind')=='company' and is_factory_file(item['path']):
                    product=next((t for t in ('硬胶囊','软胶囊','粉剂','片剂','条包') if t in terms and t in stem),None)
                    if product:choices.append((15,key))
            if sc.get('evidenceKind')=='company':
                choices=[(score,key) for score,key in choices if is_factory_file(items.get(key,{}).get('path',''))]
        if index in subjects:
            choices=[(score,key) for score,key in choices if key in items and any(
                word in (' '.join(tags.get(key,{}).get('terms',[]))+' '+items[key]['path']) for word in subjects[index])]
        if allowed is not None:
            choices=[candidate for candidate in choices if candidate[1] in allowed]
        if choices:opportunities.append((max(s for s,k in choices),index,choices))
    for _,index,choices in sorted(opportunities,key=lambda opp:(-opp[0],opp[1])):
        if len(selected)>=2:break
        for _,key in sorted(choices,key=lambda choice:-choice[0]):
            if key in used or key not in items:continue
            info=items[key];source=library/info['path']
            filename='library-'+key+'.jpg';dest=ep/'film/assets'/filename
            moment=tags.get(key,{}).get('at',1.2)
            old=previous.get(index,{})
            if not source.is_file():continue
            if source_group(source) and source_group(source) in used_groups:continue
            with source.open('rb') as stream:
                if hashlib.file_digest(stream,'sha256').hexdigest() in recent_hashes:continue
            if dest.exists() and old.get('key')==key and old.get('size')==info['size'] and old.get('mtime')==info['mtime']:
                dhash=old['dhash']
            else:
                if not source.is_file():continue
                try:dhash=asset_frame(source,moment,dest)
                except (OSError,subprocess.SubprocessError):continue
            if any((int(dhash,16)^int(h,16)).bit_count()<=5 for h in similarities):continue
            used.add(key);similarities.append(dhash)
            selected.append(dict(scene=index,key=key,path=str(source),at=moment,asset=filename,dhash=dhash,size=info['size'],mtime=info['mtime']))
            sc=plan['scenes'][index]
            sc['selectedPhoto']=filename;sc['photo']=filename
            sc.setdefault('design',{})['asset']=filename
            break
    generated=[]
    for shot in fallback:
        index=shot['scene'];sc=plan['scenes'][index]
        if sc.get('selectedPhoto') or sc.get('evidenceShot') or not (ep/'film/assets'/shot['asset']).is_file():continue
        if Path(shot['asset']).name!=shot['asset']:raise ValueError('备选素材需保存在本集工程内')
        sc['selectedPhoto']=shot['asset'];sc['photo']=shot['asset']
        sc.setdefault('design',{})['asset']=shot['asset']
        generated.append(shot)
    state=dict(root=str(library),source=plan['source'],shots=sorted(selected,key=lambda s:s['scene']),generated=generated,evidence=evidence)
    if prior.get('source')==plan['source'] and prior.get('clips'):state['clips']=prior['clips']
    save(checkpoint,state)
    return selected

if __name__=='__main__':
    contact()
