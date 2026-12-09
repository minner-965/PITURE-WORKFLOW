"""Render a dynamic, approved MixCut timeline with the factory production engine."""
import argparse, hashlib, json, os, shutil, sqlite3, subprocess, sys, tempfile
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
if os.environ.get('MIXCUT_CONTENT_MODULES'):
    sys.path.insert(0, os.environ['MIXCUT_CONTENT_MODULES'])
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from brief import ROOT
from cut import FPS, render_shot, run
from brand_preview import prepare_branded_captions, verify_production_marks
from caption_bridge import display_caption, display_captions, format_srt
from fresh_cut import shots_from_library
from fresh_library import write_json
from episode_production import mix, picture_check
from media_index import FF, probe
from sound import RATE, analyse
from promo.remix import ffread
from promo_balance import read_wav
from single_line import load

PORTABLE = Path(__file__).resolve().parents[3]
WORKSPACE = Path(os.environ.get('MIXCUT_MATRIX_WORKSPACE', str(PORTABLE.parent)))
MATRIX = WORKSPACE if (WORKSPACE/'content/store.py').is_file() else WORKSPACE/'矩阵制片'
CONTENT_DATA = Path(os.environ.get('MIXCUT_CONTENT_DATA', str(MATRIX/'内容生产数据')))
FONT = PORTABLE/'project/work/migration_factory/new-episode-font/NotoSerifSC-Black.ttf'

def emit(kind, **fields): print(json.dumps({'type':kind, **fields},ensure_ascii=False),flush=True)
def digest(path):
    with open(path,'rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()
def keys(obj, allowed, where):
    extra=set(obj)-set(allowed)
    if extra: raise ValueError(f'{where} 不支持字段: {sorted(extra)}')
def display_dimensions(stream):
    """Dimensions of the frame FFmpeg supplies after its default autorotation."""
    width, height = int(stream['width']), int(stream['height'])
    rotations = [float(x['rotation']) for x in stream.get('side_data_list', []) if 'rotation' in x]
    if not rotations and 'rotate' in stream.get('tags', {}):
        rotations = [float(stream['tags']['rotate'])]
    if rotations:
        angle = rotations[0] % 360
        if any(abs((v - rotations[0]) % 360) > .01 for v in rotations[1:]):
            raise ValueError('视频旋转元数据不一致')
        if min(abs(angle - q) for q in (0, 90, 180, 270, 360)) > .01:
            raise ValueError('视频旋转角度不是直角，无法安全计算画面区域')
        if min(abs(angle - 90), abs(angle - 270)) < .01:
            width, height = height, width
    return width, height
def render(req):
    keys(req,('version','title','title_lines','focus','output_file','narration','bgm','music_sha256','music_bpm','subtitles','shots','source_text','caption_baseline','audio_mode','title_persistent','sound_effects_enabled','sound_effects_word_cues','footage_frame_enabled'),'请求')
    if 'footage_frame_enabled' in req and type(req['footage_frame_enabled']) is not bool: raise ValueError('画框开关必须为布尔值')
    if 'sound_effects_enabled' in req and type(req['sound_effects_enabled']) is not bool: raise ValueError('特效音开关必须为布尔值')
    if req.get('version')!=1: raise ValueError('仅支持契约版本1')
    title=req['title']; lines=req['title_lines']; focus=req['focus']
    if not title or ''.join(lines)!=title or not focus or focus not in title or not 1<=len(lines)<=2: raise ValueError('标题断行或重点词无效')
    if not FONT.is_file(): raise ValueError('完整标题字体不存在')
    font=ImageFont.truetype(str(FONT),135)
    missing=bytes(font.getmask(chr(0x10ffff)))
    for char in set(title):
        if not char.isspace() and bytes(font.getmask(char))==missing: raise ValueError('标题字体缺字: '+char)
    # Reuse the production library's identity and reference-scope exclusions.
    sys.path.insert(0, os.environ.get('MIXCUT_CONTENT_MODULES', str(MATRIX/'content')))
    from matching import excluded_factory_media
    from source_caption_guard import apply_reviewed_crop
    dbfile=CONTENT_DATA/'content.sqlite3'
    if not dbfile.is_file(): raise ValueError('无法核查正式素材来源范围')
    with sqlite3.connect(dbfile.resolve().as_uri()+'?mode=ro',uri=True) as db:
        blocked={rid.lower() for rid,raw in db.execute('SELECT id,data FROM refs') if json.loads(raw).get('scope_status') in ('异业','食品用途待核','包装类','AI生成','非工厂场景','非四剂型')}
    output=Path(req['output_file'])
    if not output.is_absolute() or output.suffix.lower()!='.mp4': raise ValueError('output_file 必须为绝对 MP4 路径')
    audio_mode=req.get('audio_mode','existing')
    if audio_mode not in ('existing','voice_only','silent','original','mixed'): raise ValueError('未知音轨模式')
    narration=Path(req['narration']) if req.get('narration') else None
    bgm=Path(req['bgm']) if req.get('bgm') else None
    if audio_mode=='existing':
        if not narration or not narration.is_file() or not bgm or not bgm.is_file(): raise ValueError('人声或配乐文件不存在')
        if req.get('music_sha256') and digest(bgm)!=req['music_sha256']: raise ValueError('配乐指纹与选择记录不一致')
        bpm=req.get('music_bpm')
        if bpm is not None and (isinstance(bpm,bool) or not isinstance(bpm,(int,float)) or not np.isfinite(bpm) or bpm<=0):
            raise ValueError('配乐节拍记录无效')
        music_rules=load(ROOT/'制作规则.json')['music']
        library_root=Path(music_rules['library_root'])
        if bgm.resolve().parent != library_root.resolve() or bgm.suffix.lower() not in ('.mp3','.m4a'):
            raise ValueError('配乐必须是当前配乐库目录中的 MP3 或 M4A 文件')
        database=CONTENT_DATA/'content.sqlite3'
        if database.exists():
            with sqlite3.connect(database.resolve().as_uri()+'?mode=ro',uri=True) as check_db:
                table=check_db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='music_withdrawn'").fetchone()
                if table and check_db.execute('SELECT 1 FROM music_withdrawn WHERE track IN (?,?)',(str(bgm),bgm.name)).fetchone():
                    raise ValueError('配乐已因版权或静音撤回')
        if str(bgm) in music_rules.get('withdrawn_tracks',[]) or bgm.name in music_rules.get('withdrawn_tracks',[]): raise ValueError('配乐已撤回')
    elif audio_mode=='voice_only':
        if not narration or not narration.is_file() or bgm: raise ValueError('纯人声模式需要人声文件且不能附带配乐')
    elif narration or bgm:
        raise ValueError('静音、原声或逐镜音频模式不能附带未明确要求的人声或配乐')
    if not req.get('shots'): raise ValueError('缺少镜头')
    total=req['shots'][-1]['last']
    if type(total) is not int or total<2: raise ValueError('影片过短或帧数无效')
    supplied=req.get('subtitles') or []
    no_captions=not any(str(c.get('text') or '') for c in supplied)
    if no_captions and req.get('source_text'): raise ValueError('缺少原稿字幕')
    cues=[]; cursor=0
    display_texts = display_captions([c.get('text', '') for c in supplied])
    for c, display_text in zip(supplied, display_texts):
        keys(c,('text','first','last'),'字幕')
        start,end=c.get('first'),c.get('last')
        if type(start) is not int or type(end) is not int or start<cursor or end<=start or end>total or not isinstance(c.get('text'),str):
            raise ValueError('字幕帧范围无效或重叠')
        if start>cursor:cues.append({'id':len(cues),'text':'','first':cursor,'last':start})
        cues.append({'id':len(cues),'text':display_text,'first':start,'last':end});cursor=end
    if cursor<total:cues.append({'id':len(cues),'text':'','first':cursor,'last':total})
    if len(cues)==1:
        split=min(75,total-1); first=cues[0]
        cues=[{**first,'id':0,'first':0,'last':split},{**first,'id':1,'first':split,'last':total}]
    media={}; specs=[]; caption_reviews=[]
    if audio_mode in ('existing','voice_only'):
        audio_info=probe(narration); audio_duration=float(audio_info['format']['duration'])
        if audio_duration > total/FPS + 1/RATE: raise ValueError('字幕总帧短于旁白，不能截断尾音')
    for i,s in enumerate(req['shots']):
        keys(s,('file','sha256','start','end','first','last','original_sha256','original_offset','label','focus','caption_baseline','audio','crop_area','footage_title'),'镜头')
        if s['first']!=(req['shots'][i-1]['last'] if i else 0) or s['last']<=s['first']: raise ValueError('镜头帧必须从0连续覆盖')
        f=Path(s['file']); sha=s['sha256'].lower()
        if not f.is_file() or digest(f)!=sha: raise ValueError('素材缺失或 SHA 不符: '+str(f))
        if sha in blocked or s.get('original_sha256','').lower() in blocked or excluded_factory_media(f,sha) or excluded_factory_media(f,s.get('original_sha256')): raise ValueError('素材被工厂库排除或来源食品用途待核: '+str(f))
        shown=(s['last']-s['first'])/FPS; motion=s['end']-s['start']
        if s['start']<0 or motion<=0 or motion/shown<.69 or motion>shown+.001: raise ValueError('源镜速度超出现场0.69–1.0范围，不允许循环')
        if ('original_sha256' in s)!=('original_offset' in s): raise ValueError('父原片指纹与偏移须同时提供')
        info=probe(f); v=next(x for x in info['streams'] if x['codec_type']=='video')
        duration=float(v.get('duration') or info['format']['duration'])
        if s['end']>duration+.002: raise ValueError('源区间超过素材长度')
        display_width,display_height=display_dimensions(v)
        item={'kind':'video','sha256':sha,'path':str(f),'relative':f.name,'duration':duration,'width':display_width,'height':display_height,'transfer':v.get('color_transfer','')}
        if 'original_sha256' in s: item.update(original_sha256=s['original_sha256'],original_offset=s['original_offset'])
        media[sha]=item
        shot_focus=s.get('focus',[.5,.5])
        if len(shot_focus)!=2 or any(not 0<=float(v)<=1 for v in shot_focus): raise ValueError('镜头焦点无效')
        spec={'frame':s['first'],'asset':sha,'in':s['start'],'motion':motion,'focus':shot_focus,'content':f.stem}
        area, caption_review = apply_reviewed_crop(sha, display_width, display_height, s.get('crop_area'),s['start'],s['end'])
        if area is not None:
            if not isinstance(area,list) or len(area)!=4 or any(type(x) is not int or x%2 for x in area): raise ValueError('裁切区域必须为四个偶数像素')
            x,y,w,h=area
            if x<0 or y<0 or w<2 or h<2 or x+w>display_width or y+h>display_height: raise ValueError('裁切区域超出显示画面')
            spec['crop_area']=area
        if caption_review:
            caption_reviews.append({'shot':i+1,'sha256':sha,'crop_area':area,'classification':caption_review['classification'],
                                    'review_evidence':caption_review['review_evidence']})
        specs.append(spec)
    if not specs or req['shots'][-1]['last']!=total: raise ValueError('镜头与字幕时长不一致')
    if req.get('source_text') and ''.join(''.join(x.split()) for x in display_texts) != ''.join(display_caption(req['source_text']).split()): raise ValueError('字幕和原稿不一致')
    output.parent.mkdir(parents=True,exist_ok=True)
    stage_root=CONTENT_DATA/'现场动态工程'; stage_root.mkdir(parents=True,exist_ok=True)
    stage=Path(tempfile.mkdtemp(prefix='factory-dynamic-',dir=stage_root))
    rules=load(ROOT/'制作规则.json'); config=rules['branding'].copy();layout=dict(config['layout']['08']);layout.update(title_lines=lines,accent_word=focus,title_font=str(FONT));
    if req.get('footage_frame_enabled'): config['flat_background']=True
    if 'caption_baseline' in req:
        baseline=int(req['caption_baseline'])
        if not (1400 if req.get('footage_frame_enabled') else 1100)<=baseline<=1600: raise ValueError('字幕基线超出安全区域')
        layout['caption_baseline']=baseline
    title_width = 1080 - 2 * round(1080 * config['logo_left_fraction'])
    while layout['title_px'] > 48 and max(ImageFont.truetype(str(FONT),layout['title_px']).getlength(line) for line in lines) > title_width:
        layout['title_px'] -= 1
    config['layout']={'dynamic':layout};config['intro_title_end_cue']={'dynamic':min(2,len(cues)-1)}
    write_json(stage/'cues.json',cues)
    emit('progress',message='制作现场标题与字幕')
    cards=prepare_branded_captions('dynamic',stage,cues,title,config,{})
    if req.get('title_persistent'):
        if not no_captions: raise ValueError('全程固定标题不能叠加逐屏字幕')
        from brand_preview import brand_layers
        _,opening,_,_=brand_layers(title,config,layout,(1080,1920))
        for card in cards: opening.save(stage/'graphics'/f'g{card["id"]:02}.png',compress_level=2)
    library={'media':list(media.values())+([{'kind':'audio','path':str(bgm)}] if bgm else [])}
    rows=shots_from_library({'shots':specs,'end_frame':total,'hlg_highlight_peak':40},library,cards)
    variants={}
    if req.get('footage_frame_enabled'):
        for i,row in enumerate(rows):
            shot=req['shots'][i]; heading=shot.get('footage_title')
            if not isinstance(heading,str) or not heading.strip() or len(heading)>20 or '\n' in heading:
                raise ValueError('画框短标题无效')
            area=row['area']; x,y,w,h=80,620,920,580
            sw,sh=area[2],area[3]
            scale=min((w-8)/sw,(h-8)/sh)
            cw=2*int(sw*scale//2);ch=2*int(sh*scale//2)
            if min(cw,ch)<4: raise ValueError('画框素材尺寸无效')
            cx=x+(w-cw)//2;cy=y+(h-ch)//2
            frame={'rect':[x,y,w,h],'titleRect':[80,535,920,65],'title':heading,'fit':'contain',
                   'borderPx':4,'cornerRadiusPx':24,'source':row['source'],'contentRect':[cx,cy,cw,ch]}
            row['footageFrame']=frame
            mask=Image.new('RGBA',(1080,1920),(239,242,235,255)); draw=ImageDraw.Draw(mask)
            draw.rounded_rectangle((x,y,x+w-1,y+h-1),radius=24,fill=(48,66,56,255))
            draw.rounded_rectangle((x+4,y+4,x+w-5,y+h-5),radius=20,fill=(0,0,0,0))
            face=ImageFont.truetype(str(FONT),42)
            while draw.textlength(heading,font=face)>900:
                face=ImageFont.truetype(str(FONT),face.size-1)
            draw.text((540,565),heading,font=face,anchor='mm',fill=(27,43,36,255))
            mask.save(stage/'graphics'/f'frame-{i+1:02}.png')
            row['frame_overlay']=str(stage/'graphics'/f'frame-{i+1:02}.png')
    for i,row in enumerate(rows):
        spec=req['shots'][i]; label=spec.get('label',''); baseline=spec.get('caption_baseline')
        # A reviewed crop already at portrait delivery ratio can fill the frame
        # with at most two pixels trimmed for the encoder's even dimensions.
        crop = spec.get('crop_area')
        if crop and row['mode'] == 'crop_fit' and abs(crop[2] - crop[3] * 9 / 16) <= 2:
            row['mode'] = 'fill'
        if label: row['label']=label  # Persist the exact overlay for independent OCR verification.
        if not label and baseline is None and not row.get('footageFrame'): continue
        if len(label)>20: raise ValueError('镜头标注过长')
        art_dir=stage/'graphics'
        if baseline is not None:
            baseline=int(baseline)
            if not (1400 if req.get('footage_frame_enabled') else 1100)<=baseline<=1600: raise ValueError('字幕基线超出安全区域')
            if baseline not in variants:
                alt_stage=stage/f'caption-{baseline}'; alt_stage.mkdir()
                alt_config=dict(config); alt_layout=dict(layout,caption_baseline=baseline)
                alt_config['layout']={'dynamic':alt_layout}
                prepare_branded_captions('dynamic',alt_stage,cues,title,alt_config,{})
                variants[baseline]=alt_stage/'graphics'
            art_dir=variants[baseline]
        marked=[]
        for cid,n in row['cards']:
            new_id=10000+i*1000+cid
            with Image.open(art_dir/f'g{cid:02}.png') as src: art=src.copy()
            if row.get('footageFrame'):
                heading=row['footageFrame']['title'];d=ImageDraw.Draw(art);face=ImageFont.truetype(str(FONT),42)
                while d.textlength(heading,font=face)>900: face=ImageFont.truetype(str(FONT),face.size-1)
                d.text((540,565),heading,font=face,anchor='mm',fill=(27,43,36,255))
            if label:
                d=ImageDraw.Draw(art);face=ImageFont.truetype(str(FONT),36)
                label_width=int(d.textlength(label,font=face))+32
                d.rounded_rectangle((max(20,1046-label_width),60,1050,118),radius=9,fill=(0,0,0,180))
                d.text((1030,89),label,font=face,anchor='rm',fill='white')
            art.save(stage/'graphics'/f'g{new_id:02}.png',compress_level=2);marked.append((new_id,n))
        row['cards']=marked
    write_json(stage/'cutplan.json',rows)
    if audio_mode=='existing':
        emit('progress',message='准备原始人声并按现场规则混音')
        run([FF,'-nostdin','-v','error','-y','-i',str(narration),'-af',f'aresample={RATE},apad,atrim=end_sample={total*(RATE//FPS)}','-ar',str(RATE),'-ac','1','-c:a','pcm_s16le',str(stage/'narration.wav')],stage/'narration.log')
        balance=mix(stage,{'music':bgm.name,'music_in':0,'bpm':req.get('music_bpm')},library,rules,total,effects_request=req)
        audio_file=stage/'mix.wav'
    elif audio_mode=='voice_only':
        run([FF,'-nostdin','-v','error','-y','-i',str(narration),'-af',f'aresample={RATE},apad,atrim=end_sample={total*(RATE//FPS)}','-ar',str(RATE),'-ac','1','-c:a','pcm_s16le',str(stage/'narration.wav')],stage/'narration.log')
        if req.get('sound_effects_enabled',True):
            from factory_effects import make_effects
            from promo_balance import master_stems
            from promo.remix import foreground_curve
            voice=read_wav(stage/'narration.wav'); effects,record=make_effects(stage,req,voice,True)
            music=np.zeros((len(voice),2)); talking=foreground_curve(voice)>.65
            if not talking.any():raise ValueError('人声有效区间为空')
            np.savez_compressed(stage/'effects-ab-input.npz',voice=voice,music=music,talking=talking,effects=effects)
            balance=master_stems(stage,voice,music,talking,rules['music'],effects=effects)
            balance.update(mode='voice_effects',sound_effects=record,narration_master=str(stage/'narration.wav'),narration_master_sha256=digest(stage/'narration.wav'))
            audio_file=stage/'mix.wav'
        else:
            shutil.copyfile(stage/'narration.wav',stage/'voice-master.wav')
            audio_file=stage/'voice-master.wav'
            balance={'mode':'voice_only','sound_effects':{'enabled':False,'events':[]}}
    elif audio_mode in ('original','mixed'):
        from native_audio_modes import build_track
        audio_shots=[]
        for shot in req['shots']:
            a=shot.get('audio') if audio_mode=='mixed' else {'mode':'original','file':shot['file'],'start':shot['start'],'end':shot['end']}
            if not a: raise ValueError('逐镜音频模式需要每镜指定音源')
            audio_shots.append({'first':shot['first'],'last':shot['last'],'audio':a})
        from media_index import FP
        audio_file=stage/'original.wav'
        balance=build_track(audio_shots,audio_file,FF,FP,stage/'audio-parts')
    else:
        audio_file=None; balance={'mode':'silent'}
    emit('progress',message='按现场编码器逐镜制作')
    with ThreadPoolExecutor(max_workers=2) as pool: clips=list(pool.map(lambda row:render_shot(stage,row),rows))
    concat=stage/'shots.ffconcat';concat.write_text('ffconcat version 1.0\n'+''.join(f"file 'cuts/{x.name}'\n" for x in clips),'ascii')
    candidate=stage/'candidate.mp4'
    args=[FF,'-nostdin','-v','error','-y','-f','concat','-safe','0','-i',str(concat)]
    if audio_file: args+=['-i',str(audio_file),'-map','0:v:0','-map','1:a:0','-c:a','aac','-b:a','224k','-ar','48000','-ac','2']
    else: args+=['-map','0:v:0','-an']
    args+=['-c:v','copy','-metadata','title='+title,'-movflags','+faststart',str(candidate)]
    run(args,stage/'export.log')
    emit('progress',message='校验画面、字幕、音轨与完整解码')
    streams=probe(candidate)['streams'];v=next(x for x in streams if x['codec_type']=='video');audios=[x for x in streams if x['codec_type']=='audio']
    if (v['codec_name'],v['width'],v['height'],v['r_frame_rate'],int(v['nb_frames'])) != ('h264',1080,1920,'25/1',total): raise ValueError('成片视频格式或帧数不符')
    if audio_file and (len(audios)!=1 or (audios[0]['codec_name'],audios[0]['sample_rate'],audios[0]['channels'])!=('aac','48000',2)): raise ValueError('成片音轨格式不符')
    if not audio_file and audios: raise ValueError('静音模式意外产生音轨')
    decode=[FF,'-nostdin','-v','error','-xerror','-i',str(candidate),'-map','0:v']
    if audio_file: decode+=['-map','0:a']
    run(decode+['-f','null','-'],stage/'decode.log')
    check_cards=[]
    for row in rows:
        frame=row['first']
        for card_id,count in row['cards']:
            original=card_id%1000 if card_id>=10000 else card_id
            check_cards.append({**cards[original], 'id':card_id, 'first':frame, 'last':frame+count})
            frame+=count
    picture=({'captions':0} if no_captions else picture_check(stage,candidate,[c for c in check_cards if c.get('text')],rows))
    if req.get('title_persistent'):
        from brand_preview import read_frames
        meta=load(stage/'branding.json'); frames=read_frames(candidate,[0,total-1])
        with Image.open(stage/'graphics/g00.png') as im: template=np.asarray(im.resize((540,960),Image.Resampling.BOX)).astype('int16')
        for box in (meta['logo_box'],meta['title_box']):
            x,y,r,b=(round(v/2) for v in box); sample=template[y:b,x:r]; ink=(sample[:,:,3]>250)&(sample[:,:,:3].min(axis=2)<150)
            if ink.sum()<100: raise ValueError('固定标题或品牌图层缺失')
            for frame in frames.values():
                delta=np.abs(frame[y:b,x:r].astype('int16')[ink]-sample[:,:,:3][ink]).mean(axis=1)
                if (delta<36).mean()<.90: raise ValueError('固定标题或品牌未贯穿全片')
        branding=meta
    else: branding=verify_production_marks('dynamic',stage,candidate,cards,config)
    branding['accent_word']=focus
    loudness=analyse(candidate) if audio_file else None
    if loudness and float(loudness['input_tp'])>-1.7: raise ValueError('AAC 峰值超出现场验收阈值')
    correlations=[]
    if audio_mode=='existing':
        source=read_wav(stage/'mix.wav'); decoded=ffread(candidate)
        if abs(len(source)-len(decoded))>1200: raise ValueError('编码音轨与已核混音长度不符')
        n=min(len(source),len(decoded));actor=read_wav(stage/'voice-master.wav')[:n];music=read_wav(stage/'music-master.wav')[:n]
        spoken=[card for card in cards if str(card.get('text') or '').strip()]
        if not spoken:raise ValueError('无法定位尾句以核验声音')
        effects=read_wav(stage/'effects-master.wav')[:n]
        heard=(decoded[:n]-music-effects).mean(axis=1);last=slice(spoken[-1]['first']*(RATE//FPS),spoken[-1]['last']*(RATE//FPS),4)
        correlations=[float(np.corrcoef(source[:n:4,k],decoded[:n:4,k])[0,1]) for k in (0,1)]
        correlations.extend([float(np.corrcoef(actor[::4],heard[::4])[0,1]),float(np.corrcoef(actor[last],heard[last])[0,1])])
        if not np.isfinite(correlations).all() or min(correlations)<.99: raise ValueError('编码人声或尾句与现场混音不一致')
    elif audio_file:
        source=read_wav(audio_file); decoded=ffread(candidate)
        if abs(len(source)-len(decoded))>1200: raise ValueError('编码音轨与源音频长度不符')
        n=min(len(source),len(decoded)); source=source[:n]; decoded=decoded[:n]
        if source.ndim>1: source=source.mean(axis=1)
        if decoded.ndim>1: decoded=decoded.mean(axis=1)
        if float(np.std(source))>1e-8:
            corr=float(np.corrcoef(source[::4],decoded[::4])[0,1]); correlations=[corr]
            if not np.isfinite(corr) or corr<.98: raise ValueError('编码音轨与逐镜源音频不一致')
    if audio_mode in ('existing','voice_only'):
        balance['voice_master'] = str(stage/'voice-master.wav')
        balance['voice_master_sha256'] = digest(stage/'voice-master.wav')
        if audio_mode == 'existing':
            balance['music_master'] = str(stage/'music-master.wav')
            balance['music_master_sha256'] = digest(stage/'music-master.wav')
            balance['mix_master'] = str(stage/'mix.wav')
            balance['mix_master_sha256'] = digest(stage/'mix.wav')
    manifest={'title':title,'frames':total,'sha256':digest(candidate),'shots':rows,'audio':balance,'picture_check':picture,'branding_check':branding,'loudness':loudness,'audio_correlations':correlations,'source_caption_reviews':caption_reviews,'stage':str(stage)}
    manifest_file=stage/'delivery.json';write_json(manifest_file,manifest)
    with tempfile.NamedTemporaryFile(dir=output.parent,prefix='.factory-ready-',suffix='.mp4',delete=False) as tmp:
        staging=Path(tmp.name)
    try:
        shutil.copyfile(candidate,staging)
        if digest(staging)!=manifest['sha256']: raise ValueError('跨目录成片复制校验失败')
        os.replace(staging,output)
    finally:
        staging.unlink(missing_ok=True)
    subtitle_file = output.with_suffix('.srt') if supplied and not no_captions else None
    if subtitle_file is not None:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=output.parent, prefix='.caption-', suffix='.tmp', delete=False) as tmp:
            tmp.write(format_srt(supplied)); subtitle_staging = Path(tmp.name)
        try:
            os.replace(subtitle_staging, subtitle_file)
        finally:
            subtitle_staging.unlink(missing_ok=True)
    emit('result',file=str(output),sha256=manifest['sha256'],manifest=str(manifest_file),subtitle_file=str(subtitle_file) if subtitle_file else None)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--request',required=True);a=p.parse_args()
    try:render(json.loads(Path(a.request).read_text(encoding='utf-8-sig')))
    except Exception as e:emit('error',message=str(e));sys.exit(1)
