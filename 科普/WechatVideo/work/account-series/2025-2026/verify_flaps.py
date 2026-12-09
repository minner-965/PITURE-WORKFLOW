"""Check blank, turning and settled split-flap states in the encoded video."""
from itertools import groupby
from math import ceil, floor
from pathlib import Path
import json
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from dispatch_board import reveal_groups
from material import series_rules
from studio_assets import ff


def read_frames(video, numbers, color=False):
    ordered = sorted(set(numbers))
    ranges = []
    for _, entries in groupby(enumerate(ordered), key=lambda pair: pair[1] - pair[0]):
        group = [n for _, n in entries]
        ranges.append(f'between(n\\,{group[0]}\\,{group[-1]})')
    pixel_format = 'rgb24' if color else 'gray'
    graph = 'select=' + '+'.join(ranges) + ',scale=360:640:flags=area,format=' + pixel_format
    raw = subprocess.check_output([
        str(ff), '-v','error','-threads','2','-filter_threads','1','-i',str(video),
        '-an','-vf',graph,'-fps_mode','passthrough','-threads','1','-f','rawvideo','-'
    ], timeout=120)
    shape = (len(ordered),640,360,3) if color else (len(ordered),640,360)
    frames = np.frombuffer(raw, dtype=np.uint8).reshape(shape)
    return dict(zip(ordered, frames, strict=True))


def screen_boxes(page, groups):
    selectors = [g['selector']+' .db-cell' for g in groups]
    selectors.extend(g['selector']+' .db-detail' for g in groups if g.get('detail'))
    probe = page.parents[2]/'template_regions.cjs'
    output = subprocess.check_output(['node',str(probe),'--bounds',str(page),*selectors], timeout=70)
    rows = json.loads(output)
    def scaled(box):
        x,y,w,h = box
        return (round(x/3)+1, round(y/3)+1, round((x+w)/3)-1, round((y+h)/3)-1)
    details = iter(rows[len(groups):])
    for g, cells in zip(groups, rows[:len(groups)], strict=True):
        if len(cells) != len(g['text']):
            raise ValueError('翻牌字数与实际画面不符：'+g['label'])
        g['boxes'] = list(map(scaled, cells))
        if g.get('detail'):
            g['noteBox'] = scaled(next(details)[0])


def glyph(frame, box):
    x,y,r,b = box
    return frame[y:b,x:r] > 150


def inspect(ep, video, timeline, plan):
    fps = 30
    groups = reveal_groups(timeline['scenes'],plan)
    screen_boxes(ep/'film/index.html',groups)
    numbers = set()
    for g in groups:
        g['first'] = round(g['sceneStart']*fps)
        g['cue'] = ceil(g['start']*fps-1e-6)
        g['hold'] = ceil((g['end']+.13)*fps)
        numbers.update(range(g['first'],g['hold']+1))
    frames = read_frames(video,numbers)
    report = []
    for g in groups:
        boxes = g['boxes']
        cue, hold = g['cue'], g['hold']
        final = [glyph(frames[hold],box) for box in boxes]
        sizes = np.array([mask.sum() for mask in final])
        if min(sizes) < 12:
            raise ValueError('翻牌落定后有缺字：'+g['label'])
        ordered = range(g['first'],hold+1)
        for n in range(g['first'],cue):
            if any(glyph(frames[n],box).sum() > max(2,size*.045) for box,size in zip(boxes,sizes)):
                raise ValueError(f'{g["label"]}在翻动前已经露字，第 {n} 帧')
        appeared = [next(n for n in ordered if glyph(frames[n],box).sum() > size*.12)
                    for box,size in zip(boxes,sizes)]
        if appeared[-1] - appeared[0] < 2:
            raise ValueError('这一行未逐格翻出：'+g['label'])
        half = final[0].shape[0]//2
        first_cell = [glyph(frames[n],boxes[0]) for n in range(cue,hold+1)]
        parts = []
        for section in (slice(None,half),slice(half,None)):
            ink = max(1,int(final[0][section].sum()))
            coverage = [mask[section].sum()/ink for mask in first_cell]
            start = next((cue+i for i,v in enumerate(coverage) if v>.15),None)
            if start is None or not any(.08<v<.92 for v in coverage):
                raise ValueError(f'{g["label"]}缺少清楚的半页翻动过程')
            parts.append(start)
        if parts[1] < parts[0]+2:
            raise ValueError('翻牌上下两半同时露字：'+g['label'])
        if g.get('detail'):
            note = g['noteBox']
            limit = max(2,glyph(frames[hold],note).sum()*.045)
            if (glyph(frames[hold],note).sum()<18 or
                    any(glyph(frames[n],note).sum()>limit for n in range(g['first'],floor((g['end']-.12)*fps)))):
                raise ValueError('右侧说明的出现时间与翻牌顺序不符：'+g['label'])
        settled = hold
        for n in reversed(range(cue,hold)):
            if any(np.count_nonzero(glyph(frames[n],box)^ink) > max(3,size*.09)
                   for box,ink,size in zip(boxes,final,sizes)):
                break
            settled = n
        g['samples'] = [max(g['first'],cue-1), floor((g['start']+g['fold']-.012)*fps),
                        round((g['start']+g['fold']+.5*g['fall'])*fps), hold]
        report.append(dict(group=g['label'], blankThroughFrame=cue-1, upperAppearsFrame=parts[0],
                           lowerAppearsFrame=parts[1], settledFrame=settled, settledSeconds=round(settled/fps,3)))
    if report[1]['settledSeconds']>series_rules['成片']['开头秒']:
        raise ValueError('翻牌开场未在三秒内揭完问题')
    pictures = read_frames(video,[n for g in groups for n in g['samples']],color=True)
    sheet = Image.new('RGB',(1120,55+len(groups)*108),'#19222a')
    draw = ImageDraw.Draw(sheet)
    font_path = Path('C:/Windows/Fonts/msyh.ttc')
    font = ImageFont.truetype(str(font_path),21) if font_path.exists() else None
    for j,word in enumerate(('空白牌面','上页揭开','下页翻落','整行落定')):
        draw.text((j*280+16,9),word if font else str(j+1),font=font,fill='#ffce73')
    for i,g in enumerate(groups):
        x,y,_,bottom=g['boxes'][0]
        right=g['boxes'][-1][2]
        for j,n in enumerate(g['samples']):
            im=Image.fromarray(pictures[n][y-3:bottom+3,x-3:right+3])
            scale=min(252/im.width,54/im.height)
            im=im.resize((round(im.width*scale),round(im.height*scale)),Image.Resampling.LANCZOS)
            y0=52+i*108
            sheet.paste(im,(j*280+10,y0))
            label=f'{n/fps:.2f} s'
            if font and j==0: label=g['label']+'  '+label
            draw.text((j*280+10,y0+57),label,font=font,fill='#f9f0dc')
    sheet.save(ep/'翻牌逐帧核验.jpg',quality=94)
    return dict(version=series_rules['成片']['翻牌显字']['版本'],frameRate=fps,
                groups=report,contactSheet='翻牌逐帧核验.jpg')
