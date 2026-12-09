"""Time each spoken phrase to its selected take and draw a single subtitle row."""

from caption_bridge import display_caption, display_captions

from bisect import bisect_right
import json
import math
import re

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from brief import FILMS, ROOT, plain
from cut import FPS
from graphics import Page, WHITE, WORD, font
from phrases import BLOCKS
from sound import clean, locate, save


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def phrase_events(code, parents):
    takes = load(ROOT / code / 'voice-check.json')
    source_blocks = FILMS[code]['blocks']
    scripts = BLOCKS[code]
    if len(scripts) != len(takes) or len(scripts) != len(source_blocks):
        raise ValueError(f'{code}: a voice block is missing')
    events = []
    parent_first = 0
    for original, script, take in zip(source_blocks, scripts, takes):
        if ''.join(map(plain, original)) != script.replace('|', ''):
            raise ValueError(f'{code}: subtitles differ from the approved script: {script}')
        asr = load((ROOT / code / take['file']).with_suffix('.asr.json'))
        score, marks, boundaries, _, _ = locate(original, asr)
        if score < .93:
            raise ValueError(f'{code}: recheck speech alignment')
        offset = 0
        for phrase in script.split('|'):
            local = bisect_right(boundaries, offset) - 1
            parent = parent_first + local
            cue = parents[parent]
            at_start = offset == boundaries[local]
            onset = cue['voice_start'] + marks[offset] - marks[boundaries[local]]
            # At an original cue boundary, the previous hold was intentionally paced.
            frame = (round(cue['start'] * FPS) if at_start else
                     round(max(cue['start'], onset - .06) * FPS))
            text = phrase
            events.append(dict(text=text, first=frame, hook=parent == 0, onset=round(float(onset), 3)))
            offset += len(clean(phrase))
        parent_first += len(original)
    for event, text in zip(events, display_captions([event['text'] for event in events])):
        event['text'] = text
    end = FILMS[code]['seconds'] * FPS
    for idx, event in enumerate(events):
        event['last'] = events[idx + 1]['first'] if idx + 1 < len(events) else end
        if event['last'] - event['first'] < .64 * FPS:
            raise ValueError(f'{code}: subtitle too short: {event}')
    if events[0]['first'] != 0 or parent_first != len(parents):
        raise ValueError(f'{code}: incomplete subtitle timeline')
    return events


def colored_letters(code, line, accent):
    pattern = '|'.join(sorted(map(re.escape, WORD[code]), key=len, reverse=True))
    highlighted = set()
    for hit in re.finditer(pattern, line):
        highlighted.update(range(hit.start(), hit.end()))
    return [(ch, accent if n in highlighted else WHITE) for n, ch in enumerate(line)]


def typeset(page, event, style, *, normalized=False):
    width, height = page.canvas.size
    if style['max_lines'] != 1 or style['simultaneous_segments'] != 1:
        raise ValueError('Expected one spoken segment and one subtitle row')
    line = event['text'] if normalized else display_caption(event['text'])
    if not line or any(c in line for c in '\n\r|'):
        raise ValueError(f'Invalid single line: {line!r}')
    scale = width / style['reference_width']
    base = style['reference_hook_px'] if event['hook'] else style['reference_body_px']
    nominal = math.floor(base * style['font_multiplier'] * scale + .5)
    target = round(width * style['preferred_ink_width_fraction'])
    lower = round(width * style['short_phrase_min_width_fraction'])
    side = math.ceil(width * style['side_margin_fraction'])
    # Measure the display text after punctuation handling.
    def advances(face):
        return [face.getlength(c) for c in line]
    face = font(nominal)
    raw = sum(advances(face))
    optical_limit = 1.40 if len(clean(line)) == 5 else 1.15
    size = round(nominal * min(optical_limit, max(1, lower / (raw + .12 * nominal * (len(line) - 1)))))
    face = font(size)
    widths = advances(face)
    tracking = max(0, min(.16 * size, (target - sum(widths)) / max(1, len(line) - 1)))
    letters = colored_letters(page.code, line, page.accent)
    strip = Image.new('RGBA', (math.ceil(sum(widths) + max(0, tracking) * len(line) + 3 * size), 3 * size))
    d = ImageDraw.Draw(strip)
    x, baseline = size, round(1.6 * size)
    for (char, color), advance in zip(letters, widths):
        d.text((round(x), baseline), char, font=face, anchor='ls', fill=color,
               stroke_width=max(1, round(2 * scale)), stroke_fill=(15, 21, 20, 238))
        x += advance + tracking
    bounds = strip.getbbox()
    if not bounds:
        raise ValueError(line)
    strip = strip.crop(bounds)
    ink_w = strip.width
    desired = min(target, width - 2 * side)
    # On very short lines a little extra white space is preferable to distorted glyphs.
    dest_w = min(desired, max(ink_w, min(lower, round(ink_w * 1.22))))
    if dest_w != ink_w:
        strip = strip.resize((dest_w, strip.height), Image.Resampling.LANCZOS)
    center_y = round(height * (.666 if event['hook'] else .792))
    left = (width - strip.width) // 2
    top = center_y - strip.height // 2
    right, bottom = left + strip.width, top + strip.height
    if left < side or width - right < side or top < height * .61 or bottom > height * .85:
        raise ValueError(f'Unsafe spoken subtitle: {line} {(left, top, right, bottom)}')
    # The legacy edit has burned-in Chinese subtitles. This opaque, phone-safe
    # backplate replaces the full extent of the old one- or two-line caption.
    # All frames above and around it come directly from the approved picture.
    panel_x = round(width * .044)
    panel_top, panel_bottom = ((1181, 1395) if event['hook'] else (1412, 1614))
    panel_top, panel_bottom = round(panel_top * scale), round(panel_bottom * scale)
    page.d.rounded_rectangle((panel_x, panel_top, width-panel_x, panel_bottom),
                             radius=round(19*scale), fill=(27, 36, 36, 255))
    page.canvas.alpha_composite(strip, (left, top))
    return dict(text=line, box=[left, top, right, bottom], nominal_px=nominal, font_px=size,
                ink_width=strip.width, width_fraction=round(strip.width / width, 4), rows=1)


def original_caption_mask(root, parent, old_bounds):
    if parent == 0:
        mask = Image.new('L', (1080, 1920))
        draw = ImageDraw.Draw(mask)
        for kind, _, left, top, right, bottom in old_bounds[0]:
            if kind == 'subtitle':
                draw.rectangle((left-5, top-5, right+5, bottom+5), fill=255)
    else:
        with Image.open(root / 'graphics' / f'g{parent:02}.png') as im:
            mask = im.getchannel('A')
        ImageDraw.Draw(mask).rectangle((0, 0, 1079, 1395), fill=0)
        mask = mask.point(lambda v: 255 if v else 0)
    return np.asarray(mask.filter(ImageFilter.MaxFilter(5))) > 0


def artwork(code, stage, rules):
    parents = load(ROOT / code / 'cues.json')
    events = phrase_events(code, parents)
    starts = [p['first'] for p in events]
    parent_starts = [round(cue['start'] * FPS) for cue in parents]
    splits = sorted(set(starts + parent_starts + [FILMS[code]['seconds'] * FPS]))
    images = stage / 'graphics'
    images.mkdir(parents=True, exist_ok=True)
    origin = ROOT / code
    old_bounds = load(origin / 'layout-bounds.json')
    masks = {}
    cards = []
    for first, last in zip(splits, splits[1:]):
        phrase_id = bisect_right(starts, first) - 1
        parent = bisect_right(parent_starts, first) - 1
        pg = Page(code)
        metrics = typeset(pg, events[phrase_id], rules['captions'], normalized=True)
        if parent not in masks:
            masks[parent] = original_caption_mask(origin, parent, old_bounds)
        if not (np.asarray(pg.canvas.getchannel('A'))[masks[parent]] == 255).all():
            raise ValueError(f'{code}: old subtitle area visible on frame {first}')
        idx = len(cards)
        pg.canvas.save(images / f'g{idx:02}.png', compress_level=3)
        cards.append(dict(id=idx, first=first, last=last, parent=parent, phrase=phrase_id, **metrics))
    save(stage / 'phrases.json', events)
    save(stage / 'layout.json', cards)
    return cards
