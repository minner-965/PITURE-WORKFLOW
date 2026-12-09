"""Render factory promotion titles, the combined brand mark and spoken captions."""

from caption_bridge import display_caption, display_captions

import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from brief import ROOT
from cut import FPS, render_shot, run
from episode_production import picture_check
from fresh_library import write_json
from graphics import font
from media_index import FF, probe
from produce_final import read_frames
from single_line import load


def vertical_wash(size, rgb, stops):
    width, height = size
    y, opacity = zip(*stops)
    alpha = np.interp(np.arange(height), y, opacity).astype('uint8')
    strip = Image.new('RGBA',(1,height),rgb)
    strip.putalpha(Image.fromarray(alpha[:,None]))
    return strip.resize((width,height))


def brand_layers(title, config, layout, size):
    width, height = size
    left = round(width*config['logo_left_fraction'])
    top = round(height*config['logo_top_fraction'])
    logo_width = round(width*config['logo_width_fraction'])
    with Image.open(config['logo_file']) as src:
        logo = src.convert('RGBA')
    logo = logo.resize((logo_width, round(logo.height*logo_width/logo.width)), Image.Resampling.LANCZOS)
    bug = Image.new('RGBA', size)
    padding = round(width*.013)
    panel = (left-padding, top-padding, left+logo.width+padding, top+logo.height+padding)
    ImageDraw.Draw(bug).rounded_rectangle(panel, radius=round(width*.016), fill=(255,255,251,246))
    bug.alpha_composite(logo, (left,top))

    opening = vertical_wash(size, (249,246,235), [(0,255),(432,251),(498,243),(565,202),
                                                  (640,114),(716,34),(790,0),(height-1,0)])
    if config.get('flat_background'): opening = Image.new('RGBA',size)
    opening.alpha_composite(logo, (left,top))
    lines = layout['title_lines']
    if ''.join(lines) != title:
        raise ValueError('主题标题断行与文案不一致')
    face = ImageFont.truetype(str(ROOT/layout['title_font']), layout['title_px'])
    draw = ImageDraw.Draw(opening)
    boxes = []
    for line_number, line in enumerate(lines):
        x = left
        y = 206 + line_number * 154
        if face.getlength(line) > width-2*left:
            raise ValueError('主题标题超过左右留白')
        boxes.append(draw.textbbox((x,y),line,font=face,anchor='lt'))
        before, accent, after = line.partition(layout['accent_word'])
        for part, color in ((before,'#1B2B24'),(accent,'#3C6E36'),(after,'#1B2B24')):
            if part:
                draw.text((x,y),part,font=face,anchor='lt',fill=color)
                x += face.getlength(part)
    title_box = (min(b[0] for b in boxes), min(b[1] for b in boxes),
                 max(b[2] for b in boxes), max(b[3] for b in boxes))
    return bug, opening, (left,top,left+logo.width,top+logo.height), title_box


def caption_layer(text, layout, size, is_intro, *, normalized=False, flat_background=False):
    if not normalized:
        text = display_caption(text)
    width, height = size
    px = layout['intro_caption_px'] if is_intro else layout['body_caption_px']
    while font(px).getlength(text) > width*.875:
        px -= 1
    face = font(px)
    anchor = (width//2,layout['caption_baseline'])
    layer = vertical_wash(size,(17,26,24),[(0,0),(1190,0),(1290,12),(1390,76),
                                          (1460,152),(1530,165),(1640,122),(1770,89),(height-1,73)])
    if flat_background:
        layer = Image.new('RGBA',size)
        bounds=ImageDraw.Draw(layer).textbbox(anchor,text,font=face,anchor='ms',stroke_width=3)
        if text:
            ImageDraw.Draw(layer).rounded_rectangle((bounds[0]-14,bounds[1]-10,bounds[2]+14,bounds[3]+10),radius=12,fill=(17,26,24,255))
    shadow = Image.new('RGBA',size)
    ImageDraw.Draw(shadow).text((anchor[0],anchor[1]+3),text,font=face,anchor='ms',
                                fill=(15,21,18,195),stroke_width=3,stroke_fill=(15,21,18,175))
    layer.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(4)))
    draw = ImageDraw.Draw(layer)
    draw.text(anchor,text,font=face,anchor='ms',fill='#FFFEF8',stroke_width=1,stroke_fill=(37,45,39,220))
    box = draw.textbbox(anchor,text,font=face,anchor='ms',stroke_width=1)
    if box[0]<width*.06 or width-box[2]<width*.06:
        raise ValueError('口播字幕超出安全边距')
    return layer, dict(box=list(box),font_px=px,nominal_px=px,ink_width=box[2]-box[0],
                       width_fraction=round((box[2]-box[0])/width,4),rows=1)


def prepare_branded_captions(code, stage, cues, title, config, recipe):
    layout = config['layout'][code]
    stop = cues[config['intro_title_end_cue'][code]]['first']
    bug, opening, logo_box, title_box = brand_layers(title, config, layout, (1080,1920))
    graphics = stage/'graphics'
    graphics.mkdir(parents=True,exist_ok=True)
    illustrations = list(recipe.get('illustrations', []))
    if recipe.get('illustration'):
        illustrations.append(recipe['illustration'])
    cue_ids = {cue['id'] for cue in cues}
    overlays = {}
    for illustration in illustrations:
        with Image.open(ROOT/'new'/illustration['file']) as src:
            if src.size != opening.size or src.mode != 'RGBA':
                raise ValueError(f"图示应为与画幅相同的 RGBA 图片：{illustration['file']}")
            graphic = src.copy()
        for cue_id in illustration['cues']:
            if cue_id not in cue_ids:
                raise ValueError(f'图示对应的字幕段不存在：{cue_id}')
            overlays.setdefault(cue_id, []).append(graphic)
    cards = []
    for cue, display_text in zip(cues, display_captions([cue['text'] for cue in cues])):
        intro = cue['first'] < stop
        overlay = (opening if intro else bug).copy()
        for graphic in overlays.get(cue['id'], []):
            overlay.alpha_composite(graphic)
        subtitle, metrics = caption_layer(display_text, layout, overlay.size, intro, normalized=True, flat_background=config.get('flat_background',False))
        overlay.alpha_composite(subtitle)
        overlay.save(graphics/f"g{cue['id']:02}.png",compress_level=2)
        cards.append({**cue, **metrics, 'text': display_text})
    write_json(stage/'branding.json',dict(logo_box=logo_box,title_box=title_box,title=title,
               title_end_frame=stop,title_seconds=stop/FPS,brand_asset=config['logo_file']))
    return cards


def audio_hash(movie):
    return subprocess.check_output([FF,'-nostdin','-v','error','-i',str(movie),'-map','0:a:0',
                                    '-c','copy','-f','hash','-hash','sha256','-'],text=True).strip()


def verify_marks(movie, original, stage, cards, logo_box, title_box, stop):
    frames_to_check = sorted({0,stop-1,stop,cards[-1]['last']-1,*[c['first'] for c in cards]})
    frames = read_frames(movie,frames_to_check)
    def half_box(box):
        x,y,r,b = (round(v/2) for v in box)
        return np.s_[y:b,x:r]
    logo_roi, title_roi = half_box(logo_box), half_box(title_box)
    with Image.open(stage/'graphics/g00.png') as src:
        template = np.asarray(src.resize((540,960),Image.Resampling.BOX)).astype('int16')
    logo_sample = template[logo_roi]
    color = logo_sample[:,:,1]-logo_sample[:,:,2]
    ink = (color>60)&(logo_sample[:,:,3]>250)
    title_sample = template[title_roi]
    glyphs = np.max(title_sample[:,:,:3],axis=2)<125
    glyphs &= title_sample[:,:,3]>253
    if np.count_nonzero(ink)<200 or np.count_nonzero(glyphs)<350:
        raise ValueError('Missing opaque logo pixels or title glyphs')
    for number, pixels in frames.items():
        logo_distance = np.mean(np.abs(pixels[logo_roi].astype(float)[ink]-logo_sample[:,:,:3][ink]),axis=1)
        if np.mean(logo_distance<36)<.92:
            raise ValueError(f'Frame {number} has no readable logo')
        if number<stop:
            title_distance = np.mean(np.abs(pixels[title_roi].astype(float)[glyphs]-title_sample[:,:,:3][glyphs]),axis=1)
            if np.mean(title_distance<36)<.92:
                raise ValueError(f'Frame {number} has no readable title')
    if original is not None:
        baseline = read_frames(original,[stop])
        mean_delta = np.mean(np.abs(frames[stop][title_roi].astype(float)-baseline[stop][title_roi]))
        if mean_delta>5:
            raise ValueError(f'Title area has not cleared on shot change: {mean_delta:.2f}')
    else:
        # Look for both the ink and the surrounding light wash. A dark product
        # or light background alone should not be mistaken for a residual title.
        post = frames[stop][title_roi].astype(float)
        difference = np.mean(np.abs(post-title_sample[:,:,:3]), axis=2)
        paper = (np.min(title_sample[:,:,:3],axis=2)>222) & (title_sample[:,:,3]>242)
        if np.mean(difference[glyphs]<36)>.90 and np.mean(difference[paper]<36)>.90:
            raise ValueError('首段字幕结束后画面仍出现开场标题')
    for filename, n in [('首帧',0),('正文',stop),('收尾',cards[-1]['last']-1)]:
        Image.fromarray(frames[n]).save(stage/f'{filename}.jpg',quality=95)


def verify_production_marks(code, stage, movie, cards, config):
    meta = load(stage/'branding.json')
    stop = cards[config['intro_title_end_cue'][code]]['first']
    if stop != meta['title_end_frame'] or meta['title'] != ''.join(config['layout'][code]['title_lines']):
        raise ValueError('首帧标题与本集定稿不符')
    verify_marks(movie,None,stage,cards,meta['logo_box'],meta['title_box'],stop)
    return meta


def render(code, rules, library):
    config = rules['branding']
    if code not in config['preview_episodes']:
        raise ValueError(f'未指定此片作为商标样片：{code}')
    original_stage = ROOT/'new'/code
    stage = original_stage/'brand-layout-v2'
    base_delivery = load(original_stage/'delivery.json')
    import sys
    sys.path.insert(0, 'F:/codex/矩阵制片/content')
    from store import configured_voices
    from render import Speech
    from contextlib import ExitStack
    voice = base_delivery.get('voice')
    if voice not in configured_voices():
        raise ValueError('原样片音色未启用，不能用于新的首帧预览')
    with ExitStack() as stack:
        identity = Speech(stack).voice_identity(voice)
    if base_delivery.get('profile') != identity['voice_sha256']:
        raise ValueError('原样片音色版本不符，不能用于新的首帧预览')
    original = Path(base_delivery['file'])
    script = load(ROOT/rules['zhenzhen_production']['scripts'])[code]
    title = script['name']
    cards = load(original_stage/'layout.json')
    original_rows = load(original_stage/'cutplan.json')
    # Keep approved crops, cuts and source in-points. Resolve each clip against
    # the library by its content hash, so moved footage can still be located.
    source_paths = {item['sha256']:item['path'] for item in library['media'] if item['kind']=='video'}
    rows = [dict(row,source=source_paths[row['key']]) for row in original_rows]
    recipes = load(ROOT/rules['zhenzhen_production']['recipes'])
    cards = prepare_branded_captions(code,stage,cards,title,config,recipes[code])
    meta = load(stage/'branding.json')
    logo_box, title_box, stop = meta['logo_box'], meta['title_box'], meta['title_end_frame']
    write_json(stage/'layout.json',cards)
    with ThreadPoolExecutor(max_workers=2) as pool:
        clips = list(pool.map(lambda row: render_shot(stage,row),rows))
    playlist = stage/'shots.ffconcat'
    playlist.write_text('ffconcat version 1.0\n'+''.join(f"file 'cuts/{p.name}'\n" for p in clips),'ascii')
    candidate = stage/'candidate.mp4'
    run([FF,'-nostdin','-v','warning','-y','-f','concat','-safe','0','-i',str(playlist),'-i',str(original),
         '-map','0:v:0','-map','1:a:0','-c','copy','-map_metadata','1','-metadata','title='+title,
         '-movflags','+faststart',str(candidate)],stage/'export.log')
    video, audio = (next(s for s in probe(candidate)['streams'] if s['codec_type']==kind) for kind in ('video','audio'))
    frames = cards[-1]['last']
    if ((video['width'], video['height'], video['r_frame_rate'], int(video['nb_frames']))!=(1080,1920,'25/1',frames)
            or abs(float(audio['duration'])-frames/FPS)>.024 or abs(float(audio['start_time']))>.005):
        raise ValueError('成片轨道和原时间线不同')
    checked_hash = audio_hash(candidate)
    if checked_hash!=audio_hash(original):
        raise ValueError('配音和配乐音轨与认可版不同')
    run([FF,'-nostdin','-v','error','-xerror','-i',str(candidate),'-map','0:v','-map','0:a','-f','null','-'],stage/'decode.log')
    qc = picture_check(stage,candidate,cards,rows)
    verify_marks(candidate,original,stage,cards,logo_box,title_box,stop)
    final = original.with_name(original.stem+'-排版优化版.mp4')
    os.replace(candidate,final)
    write_json(stage/'delivery.json',dict(file=str(final),frames=frames,seconds=frames/FPS,brand_asset=config['logo_file'],
               logo_box=logo_box,title=title,title_box=title_box,title_seconds=stop/FPS,audio_hash=checked_hash,**qc))
    return final
