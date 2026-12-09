"""Render the three approved Q8 factory promos from their actual spoken timelines."""
from caption_bridge import display_captions
import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path

import numpy as np
from PIL import Image

from brief import PUBLIC, ROOT, zhenzhen_batch
from cut import FPS, render_shot, run
from episode_graphics import section
from episode_production import mix, picture_check, plan
from fresh_library import INDEX, write_json
from graphics import Page
from media_index import FF, probe
from promo.remix import ffread
from promo_balance import read_wav
from single_line import load, typeset
from sound import RATE, analyse, clean


def prepare_captions(code, stage, cues, style, illustration=None):
    directory = stage / 'graphics'
    directory.mkdir(parents=True, exist_ok=True)
    illustration = illustration or {}
    cards = []
    for cue, display_text in zip(cues, display_captions([cue['text'] for cue in cues])):
        cue={**cue, 'text':display_text}
        page = Page(code)
        if cue['id'] == 0:
            section(page.d, code)
        if cue['id'] in illustration.get('cues', ()):
            with Image.open(ROOT/'new'/illustration['file']) as graphic:
                if graphic.size != page.canvas.size or graphic.mode != 'RGBA':
                    raise ValueError('Expected a transparent full-frame diagram')
                page.canvas.alpha_composite(graphic)
        # Four- and five-character lines use a modest optical increase. Keep
        # the two characters in the short '有货' dialogue naturally spaced.
        count = len(clean(cue['text']))
        short_style = dict(style, font_multiplier=style['font_multiplier'] * 1.15) if 3 <= count <= 5 else style
        metrics = typeset(page, cue, short_style, normalized=True)
        cards.append({**cue, **metrics})
        page.canvas.save(directory / f"g{cue['id']:02}.png", compress_level=2)
    return cards


def check_delivery(code, stage, movie, cards, rows, script, rules):
    total = cards[-1]['last']
    if total != load(stage/'cues.json')[-1]['last'] or len(read_wav(stage/'narration.wav')) != total*(RATE//FPS):
        raise ValueError('Final frame must coincide with both the narration and its last spoken caption')
    info = probe(movie)['streams']
    video = next(s for s in info if s['codec_type'] == 'video')
    audio = next(s for s in info if s['codec_type'] == 'audio')
    if (video['codec_name'], video['width'], video['height'], video['r_frame_rate'], int(video['nb_frames']),
        audio['codec_name'], audio['channels'], audio['sample_rate']) != ('h264',1080,1920,'25/1',total,'aac',2,'48000'):
        raise ValueError(f'{code}: video or audio stream differs from the export timeline')
    if any(abs(float(s['duration']) - total/FPS) > .025 or abs(float(s['start_time'])) > .005 for s in (audio, video)):
        raise ValueError('Audio and picture durations differ')
    run([FF, '-nostdin', '-v', 'error', '-xerror', '-threads', '2', '-i', str(movie),
         '-map', '0:v', '-map', '0:a', '-f', 'null', '-'], stage/'decode.log')
    approved = ''.join(''.join(block) for block in script['blocks'])
    spoken = cards
    if clean(''.join(c['text'] for c in spoken)) != clean(approved):
        raise ValueError('Captions do not match the provided script')
    margin = 1080 * rules['captions']['side_margin_fraction'] - 1
    if any(c['rows'] != 1 or min(c['box'][0],1080-c['box'][2]) < margin for c in spoken):
        raise ValueError('Caption exceeds the safe area or contains multiple rows')
    picture = picture_check(stage, movie, cards, rows)
    source = read_wav(stage/'mix.wav')
    decoded = ffread(movie)
    if abs(len(source)-len(decoded)) > 1200:
        raise ValueError('AAC does not end with the verified mix')
    n = min(len(source),len(decoded))
    actor = read_wav(stage/'voice-master.wav')[:n]
    music = read_wav(stage/'music-master.wav')[:n]
    if (stage/'sound-effects.json').is_file():
        from factory_effects import verify_legacy_effects
        picture['sound_effects']=verify_legacy_effects(stage,decoded)
    effect=read_wav(stage/'effects-master.wav')[:n] if (stage/'sound-effects.json').is_file() else 0
    heard = (decoded[:n]-music-effect).mean(axis=1)
    last = slice(spoken[-1]['first']*(RATE//FPS),spoken[-1]['last']*(RATE//FPS),4)
    overall_match = min(float(np.corrcoef(source[:n:4,k], decoded[:n:4,k])[0,1]) for k in (0,1))
    voice_match = float(np.corrcoef(actor[::4],heard[::4])[0,1])
    end_match = float(np.corrcoef(actor[last],heard[last])[0,1])
    if min(overall_match, voice_match, end_match) < .99 or not np.isfinite([voice_match,end_match]).all():
        raise ValueError('Inspect the encoded voice track and the last phrase')
    loudness = analyse(movie)
    if float(loudness['input_tp']) > -1.7:
        raise ValueError(f'Encoded peak exceeds the headroom target: {loudness}')
    voice = load(stage/'voice-check.json')
    batch = zhenzhen_batch(code, rules)
    profile_id = rules['voice']['additional_profiles'][batch['voice']]['id']
    if (voice['name'], voice['profile'], voice['engine']) != (batch['voice'], profile_id, batch['engine']):
        raise ValueError('Prepared narration does not use the approved VoiceStudio Q8 character')
    return dict(**picture, frames=total, seconds=total/FPS, outro_seconds=0,
                unique_shots=len({r['key'] for r in rows}),
                studio='VoiceStudio', voice=voice['name'], profile=voice['profile'], engine=voice['engine'],
                narration_sha256=voice['narration_sha256'],
                tempo=voice['measured_tempo'], aac_correlation=round(overall_match,6),
                voice_correlation=round(voice_match,6), last_line_correlation=round(end_match,6),
                true_peak_dbtp=float(loudness['input_tp']), integrated_lufs=float(loudness['input_i']))


def render(code, rules, library, *, stage_override=None, output_override=None):
    stage = Path(stage_override) if stage_override else ROOT/'new'/code
    batch = zhenzhen_batch(code, rules)
    script = load(ROOT/batch['scripts'])[code]
    recipe = load(ROOT/batch['recipes'])[code]
    cues = load(stage/'cues.json')
    if [c['id'] for c in cues] != list(range(len(cues))) or cues[0]['first'] != 0:
        raise ValueError(f'{code}: missing first caption')
    if any(c['last'] <= c['first'] for c in cues) or any(a['last'] != b['first'] for a,b in zip(cues,cues[1:])):
        raise ValueError(f'{code}: gaps in subtitle timeline')
    branded = code in rules.get('branding', {}).get('production_episodes', [])
    if branded:
        from brand_preview import prepare_branded_captions
        cards = prepare_branded_captions(code, stage, cues, script['name'], rules['branding'], recipe)
    else:
        cards = prepare_captions(code, stage, cues, rules['captions'], recipe.get('illustration'))
    locked = load(ROOT/'new'/code/'cutplan.json') if stage_override else None
    rows = plan(recipe, library, cards, locked_history=locked)
    write_json(stage/'layout.json', cards)
    write_json(stage/'cutplan.json', rows)
    selection=None
    if stage_override is None:
        from factory_effects import prepare_new_music
        recipe,library,selection=prepare_new_music(stage,recipe,library,script['name'],f"factory:{code}:{script['name']}")
    balance = mix(stage, recipe, library, rules, cards[-1]['last'], effects_request=True if stage_override is None else None)
    if selection is not None:balance['music_selection']=selection
    with ThreadPoolExecutor(max_workers=2) as pool:
        clips = list(pool.map(lambda row: render_shot(stage,row),rows))
    concat = stage/'shots.ffconcat'
    concat.write_text('ffconcat version 1.0\n'+''.join(f"file 'cuts/{p.name}'\n" for p in clips),'ascii')
    movie = stage/'candidate.mp4'
    mux = [FF,'-nostdin','-v','error','-y','-f','concat','-safe','0','-i',str(concat),'-i',str(stage/'mix.wav'),
           '-map','0:v:0','-map','1:a:0','-c:v','copy','-c:a','aac','-b:a','224k','-ar','48000','-ac','2',
           '-metadata','title='+script['name'],'-movflags','+faststart',str(movie)]
    run(mux,stage/'export.log')
    peak = float(analyse(movie)['input_tp'])
    if peak > -1.7:
        # AAC can overshoot a PCM peak. Reduce the shared gain from the
        # original tracks and encode again, preserving every transient.
        ceiling = rules['music']['mix_peak_ceiling_dbfs'] - (peak + 2.1)
        reserve = dict(rules,music=dict(rules['music'],mix_peak_ceiling_dbfs=ceiling))
        balance = mix(stage, recipe, library, reserve, cards[-1]['last'], effects_request=True if stage_override is None else None)
        run(mux,stage/'export.log')
    if selection is not None:balance['music_selection']=selection
    checked = check_delivery(code,stage,movie,cards,rows,script,rules)
    if branded:
        from brand_preview import verify_production_marks
        verified = verify_production_marks(code, stage, movie, cards, rules['branding'])
        if verified:
            checked.update(verified)
    final = (Path(output_override) if output_override else PUBLIC.parent/batch['output_folder'])/f"{code}-{script['name']}.mp4"
    final.parent.mkdir(parents=True,exist_ok=True)
    os.replace(movie,final)
    write_json(stage/'delivery.json',dict(file=str(final),bytes=final.stat().st_size,
               indexed_at=library['scanned_at'],music=balance,**checked))
    print(f'Delivered {code}: {final}',flush=True)
    return final


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    rules = load(ROOT/'制作规则.json')
    parser.add_argument('codes',nargs='+',choices=rules['zhenzhen_production']['episodes'])
    args = parser.parse_args()
    library = load(INDEX)
    for code in args.codes:
        render(code,rules,library)
