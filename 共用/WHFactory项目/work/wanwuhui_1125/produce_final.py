"""万物荟工厂宣传口播的交付入口，读取同目录的《制作规则.json》。

从素材库选匹配工厂推广内容的明亮配乐，并使用 MixCut 当前启用音色。
以企业宣传混音为固定基准，提高人声、降低 BGM，保留说话时的音乐闪避。
字幕以原版 1.5 倍字号排版，逐段、单行随口播切换，接近占满左右并留边。
用户新提出的每项修改，须同时写入执行依据、项目规则及长期记忆。
"""
from concurrent.futures import ThreadPoolExecutor
import argparse
import json
import os
from pathlib import Path
import subprocess

import numpy as np
from PIL import Image, ImageDraw

from brief import FILMS, PUBLIC, ROOT
from cut import FPS, run
from media_index import FF, probe
from promo.remix import ffread, video_hash
from promo_balance import read_wav, remix
from single_line import artwork, load
from sound import RATE, analyse, save

RULES_FILE = ROOT / '制作规则.json'
DESTINATION = PUBLIC.parent / '万物荟跨境口播三条-人声增强单行大字幕版'


def export_picture(code, source, cards, stage, movie, source_spans=None):
    playlist = stage / 'captions.ffconcat'
    sequence = ['ffconcat version 1.0']
    for card in cards:
        sequence.extend([f"file 'graphics/g{card['id']:02}.png'",
                         f"duration {(card['last'] - card['first']) / FPS:.4f}"])
    sequence.append(f"file 'graphics/g{cards[-1]['id']:02}.png'")
    playlist.write_text('\n'.join(sequence) + '\n', encoding='ascii')
    graph = '[1:v]fps=25,crop=1080:480:0:1160,format=yuva420p[caption];'
    picture_input = '[0:v]'
    if source_spans:
        keep = '+'.join(f'between(n,{a},{b-1})' for a,b in source_spans)
        graph += f"[0:v]select='{keep}',setpts=N/({FPS}*TB)[excerpts];"
        picture_input = '[excerpts]'
    graph += picture_input + '[caption]overlay=0:1160:format=yuv420:eof_action=repeat[picture]'
    # Archival edits may switch from TV to full-range YUV at a shot boundary.
    # Convert each source frame using its real range first. A raw pipe gives the
    # subtitle compositor one stable BT.709 stream, so its timeline never resets.
    decode = [FF, '-nostdin', '-v', 'error', '-xerror', '-threads', '2', '-i', str(source),
              '-an', '-map', '0:v:0', '-filter_threads', '2', '-vf',
              'scale=iw:ih:in_range=auto:out_range=tv:flags=bicubic,format=yuv420p',
              '-fps_mode', 'passthrough', '-threads:v', '1', '-pix_fmt', 'yuv420p', '-f', 'rawvideo', 'pipe:1']
    encode = [FF, '-nostdin', '-hide_banner', '-v', 'warning', '-y', '-filter_complex_threads', '2',
         '-f', 'rawvideo', '-pixel_format', 'yuv420p', '-video_size', '1080x1920', '-framerate', str(FPS),
         '-color_range', 'tv', '-colorspace', 'bt709', '-color_trc', 'bt709', '-color_primaries', 'bt709',
         '-i', 'pipe:0', '-f', 'concat', '-safe', '0', '-threads', '1', '-i', str(playlist),
         '-i', str(stage / 'mix.wav'), '-filter_complex', graph, '-map', '[picture]', '-map', '2:a:0',
         '-t', str(cards[-1]['last'] / FPS), '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '15.5',
         '-threads:v', '2', '-pix_fmt', 'yuv420p', '-g', '50', '-color_primaries', 'bt709',
         '-color_trc', 'bt709', '-colorspace', 'bt709', '-video_track_timescale', '25000',
         '-c:a', 'aac', '-b:a', '224k', '-ar', str(RATE), '-ac', '2', '-map_metadata', '-1',
         '-metadata', 'title=' + FILMS[code]['name'], '-movflags', '+faststart', str(movie)]
    with (stage / 'export.log').open('wb') as log:
        with subprocess.Popen(decode, stdout=subprocess.PIPE, stderr=log) as picture:
            try:
                result = subprocess.run(encode, stdin=picture.stdout, stdout=log, stderr=log)
            finally:
                picture.stdout.close()
            decode_status = picture.wait()
    if result.returncode or decode_status:
        raise RuntimeError((stage / 'export.log').read_text(encoding='utf8', errors='replace')[-1800:])


def read_frames(movie, numbers):
    # Some archival H.264 cuts change their color tags midstream. FFmpeg may
    # reinitialize filters there and reset their local frame counter. The movie
    # timestamps stay continuous and these approved timelines are 25 fps CFR.
    keep = '+'.join(f'eq(round(t*{FPS}),{n})' for n in numbers)
    args = [FF, '-nostdin', '-v', 'error', '-xerror', '-threads', '2', '-i', str(movie), '-map', '0:v',
            '-an', '-filter_threads', '2', '-vf', f"select='{keep}',scale=540:960:flags=area",
            '-fps_mode', 'passthrough', '-threads:v', '1', '-pix_fmt', 'rgb24', '-f', 'rawvideo', '-']
    result = np.frombuffer(subprocess.check_output(args), np.uint8).reshape(-1, 960, 540, 3)
    if len(numbers) != len(result):
        raise ValueError(f'Expected {len(numbers)} validation frames from {movie}, got {len(result)}')
    return dict(zip(numbers, result))


def check_frames(source, movie, cards, stage, source_spans=None):
    samples = [(c['first'] + c['last'] - 1) // 2 for c in cards]
    numbers = sorted({*samples, *(c['first'] for c in cards), *(c['last'] - 1 for c in cards)})
    frame_map = [n for a,b in source_spans for n in range(a,b)] if source_spans else range(cards[-1]['last'])
    rendered = read_frames(movie, numbers)
    original = read_frames(source, [frame_map[n] for n in numbers])
    sheet = Image.new('RGB', (5 * 198, ((len(cards) + 4) // 5) * 366), (31, 36, 37))
    label = ImageDraw.Draw(sheet)
    matches, picture_errors = [], []
    references = {}
    for n in numbers:
        c = next(item for item in cards if item['first'] <= n < item['last'])
        i = c['id']
        if i not in references:
            with Image.open(stage / 'graphics' / f'g{i:02}.png') as im:
                references[i] = np.asarray(im.resize((540, 960), Image.Resampling.BOX))
        ref = references[i]
        actual = rendered[n]
        ink = (ref[:, :, 3] > 251) & (ref[:, :, :3].min(axis=2) > 99)
        if ink.sum() < 350:
            raise ValueError(f'No legible glyphs on card {i}')
        differences = np.abs(actual.astype(np.int16) - ref[:, :, :3].astype(np.int16)).mean(axis=2)
        agree = float(np.mean(differences[ink] < 35))
        if agree < .92:
            raise ValueError(f'Caption mismatch at frame {n}, card {i}: {agree:.4f}')
        # The top half includes the product action and original explanatory graphic.
        # A low pixel error there also catches a picture or shot timing offset.
        error = float(np.abs(actual[:575].astype(np.int16) - original[frame_map[n]][:575].astype(np.int16)).mean())
        if error > 2.5:
            raise ValueError(f'Picture out of alignment at frame {n}: {error:.3f}')
        matches.append(agree)
        picture_errors.append(error)
        if n in samples:
            j = samples.index(n)
            x, y = (j % 5) * 198, (j // 5) * 366
            pic = Image.fromarray(actual).resize((192, 342), Image.Resampling.LANCZOS)
            sheet.paste(pic, (x, y))
            label.text((x+4, y+345), f'{n/FPS:.1f}s', fill='white')
    sheet.save(stage / 'phone-contact.jpg', quality=94)
    return min(matches), max(picture_errors)


def validate(code, movie, source, stage, cards, rules, source_spans=None):
    frames = cards[-1]['last']
    seconds = frames / FPS
    streams = probe(movie)['streams']
    v, a = [next(s for s in streams if s['codec_type'] == kind) for kind in ('video', 'audio')]
    if (v['codec_name'], v['width'], v['height'], v['r_frame_rate'], int(v['nb_frames']),
        a['codec_name'], a['channels'], int(a['sample_rate'])) != ('h264',1080,1920,'25/1',frames,'aac',2,RATE):
        raise ValueError(f'{code}: invalid delivery format')
    if max(abs(float(s['duration']) - seconds) for s in (v, a)) > .035:
        raise ValueError(f'{code}: audio/video duration mismatch')
    run([FF, '-nostdin', '-v', 'error', '-xerror', '-threads', '2', '-i', str(movie), '-map', '0:v',
         '-map', '0:a', '-f', 'null', '-'], stage / 'decode.log')
    wave = read_wav(stage / 'mix.wav')
    delivered = ffread(movie)
    if abs(len(wave) - len(delivered)) >= 1200:
        raise ValueError(f'{code}: AAC length mismatch')
    length = min(len(wave), len(delivered))
    corr = min(float(np.corrcoef(wave[:length:4, ch], delivered[:length:4, ch])[0, 1]) for ch in (0, 1))
    loud = analyse(movie)
    if corr < .99 or float(loud['input_tp']) >= -.5 or not -15.8 < float(loud['input_i']) < -11:
        raise ValueError(f'{code}: audio verification failed {corr:.6f}: {loud}')
    ink, image_error = check_frames(source, movie, cards, stage, source_spans)
    widths = [c['width_fraction'] for c in cards]
    if min(widths) < rules['captions']['short_phrase_min_width_fraction'] - .025:
        raise ValueError(f'{code}: caption too narrow')
    checked = dict(seconds=seconds, frames=int(v['nb_frames']), captions=len({c['phrase'] for c in cards}),
                width_fraction=[min(widths), max(widths)], single_line=all(c['rows'] == 1 for c in cards),
                nominal_font_px=sorted({c['nominal_px'] for c in cards}), min_caption_match=round(ink,4),
                max_picture_pixel_error=round(image_error,3), integrated_lufs=float(loud['input_i']),
                true_peak_dbtp=float(loud['input_tp']), aac_correlation=round(corr,6))
    if source_spans:
        from voice_tempo import verify_encoded_pauses
        checked['exported_pause_check'] = verify_encoded_pauses(code, stage, delivered, rules)
    return checked


def publish_candidate(code, rules, stage=None, source_spans=None):
    """A candidate can be checked again without another lossy picture encode."""
    stage = stage or ROOT / 'production' / code
    source = Path(load(ROOT / 'promo' / code / 'verification.json')['file'])
    movie = stage / 'candidate.mp4'
    checked = validate(code, movie, source, stage, load(stage / 'layout.json'), rules, source_spans)
    final = DESTINATION / source.name
    if source_spans:
        pace = load(stage / 'tempo.json')
        rate = pace['requested_tempo']
        final = PUBLIC.parent / '万物荟语速试片' / f"{source.stem}-{rules['voice']['profile_name']}{rate:g}倍速.mp4"
        checked['tempo'] = pace
    final.parent.mkdir(parents=True, exist_ok=True)
    os.replace(movie, final)
    from contextlib import ExitStack
    from render import Speech
    from fresh_cut import audio_digest
    with ExitStack() as stack:
        identity=Speech(stack).voice_identity(rules['voice']['profile_name'])
    save(stage / 'delivery.json', dict(file=str(final), bytes=final.stat().st_size,
                                      **checked, mix=load(stage / 'balance.json'),
                                      voice_identity=identity, voice_audio_sha256=audio_digest(final)))
    print('Delivered', code, final, checked['seconds'], 'seconds', checked['captions'], 'captions', flush=True)


def build(code, rules):
    rate = rules['voice'].get('tempo', 1.0)
    pace_edit = rate != 1 or 'pause_review' in rules['voice']
    stage = ROOT / 'tempo' / f'{rate:g}x' / code if pace_edit else ROOT / 'production' / code
    stage.mkdir(parents=True, exist_ok=True)
    last = load(ROOT / 'promo' / code / 'verification.json')
    source = Path(last['file'])
    if video_hash(source) != last['encoded_video_hash']:
        raise ValueError(f'{code}: reference picture differs from the approved cut')
    for selected in load(ROOT / code / 'voice-check.json'):
        take = load((ROOT / code / selected['file']).with_suffix('.source.json'))
        from contextlib import ExitStack
        from render import Speech
        import hashlib
        with ExitStack() as stack:
            identity = Speech(stack).voice_identity(rules['voice']['profile_name'])
        audio = ROOT / code / selected['file']
        if (take.get('identity') != identity or take.get('name') != rules['voice']['profile_name']
                or not audio.is_file() or take.get('sha256') != hashlib.sha256(audio.read_bytes()).hexdigest()):
            raise ValueError(f'{code}: 旧录音缺少当前音色完整身份或指纹，须按当前登记重录')
    cards = artwork(code, stage, rules)
    spans = None
    if pace_edit:
        from voice_tempo import retime
        cards, spans = retime(code, stage, cards, rules)
    else:
        remix(code, stage, rules)
    movie = stage / 'candidate.mp4'
    print('Rendering', code, len({c['phrase'] for c in cards}), 'spoken captions', flush=True)
    export_picture(code, source, cards, stage, movie, spans)
    publish_candidate(code, rules, stage, spans)


def main(args=None):
    rules = load(RULES_FILE)
    import sys
    sys.path.insert(0, str(Path('F:/codex/矩阵制片/content')))
    from contextlib import ExitStack
    from render import Speech
    from store import configured_voices
    enabled = configured_voices()
    with ExitStack() as stack:
        identities = {name: Speech(stack).voice_identity(name) for name in enabled}
    primary = enabled[0]
    identity = identities[primary]
    rules['voice'].update(profile_name=primary, project_profile_id=identity['voice_sha256'],
                          engine=identity['engine'], tempo=identity['tempo'])
    rules['voice']['additional_profiles'] = {
        name: dict(id=entry['voice_sha256'], engine=entry['engine'], tempo=entry['tempo'])
        for name, entry in identities.items()}
    rules.get('zhenzhen_production', {})['voice'] = primary
    parser = argparse.ArgumentParser(description='导出万物荟工厂宣传口播')
    parser.add_argument('episodes', nargs='*', metavar='片号')
    parser.add_argument('--brand-preview', action='store_true', help='用已定稿的镜头和音轨单独导出首帧主题与商标样片')
    parser.add_argument('--historical-archive', action='store_true', help='仅08/10/11/12：从同SHA归档复现到隔离目录，不交付')
    parser.add_argument('--voice', choices=[rules['voice']['profile_name'],*rules['voice'].get('additional_profiles',{})])
    request=parser.parse_args(args)
    if request.voice:
        primary = request.voice
        identity = identities[primary]
        rules['voice'].update(profile_name=primary, project_profile_id=identity['voice_sha256'], engine=identity['engine'], tempo=identity['tempo'])
    rules['zhenzhen_production']['voice'] = primary
    if request.historical_archive:
        import shutil, tempfile
        from historical_sources import ALLOWED, resolve
        from fresh_library import INDEX
        if request.brand_preview or request.voice or not request.episodes or not set(request.episodes).issubset(ALLOWED):
            parser.error('历史归档模式须明确指定08、10、11或12，不能搭配其他模式')
        library, records=resolve(request.episodes,load(INDEX))
        base=Path(tempfile.mkdtemp(prefix='历史复现-',dir=PUBLIC.parent))
        print('历史复现隔离目录',base,flush=True)
        from new_promo_render import render
        for code in dict.fromkeys(request.episodes):
            stage=base/'工程'/code; stage.mkdir(parents=True)
            for name in ('cues.json','narration.wav','voice-check.json'):
                shutil.copy2(ROOT/'new'/code/name,stage/name)
            render(code,rules,library,stage_override=stage,output_override=base/'成片')
        (base/'历史素材归档回读.json').write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf8')
        return
    if request.brand_preview:
        enabled=rules['branding']['preview_episodes']
        codes=list(dict.fromkeys(request.episodes or enabled))
        if not set(codes).issubset(enabled):
            parser.error('本次首帧标题与商标样片支持的片号为 '+ '、'.join(enabled))
        if request.voice and request.voice!=rules['zhenzhen_production']['voice']:
            parser.error('首帧标题与商标样片沿用已定稿的配音')
        from fresh_library import refresh
        from brand_preview import render
        library=refresh(rules['media_roots'])
        for code in codes:
            render(code,rules,library)
        return
    production=rules.get('new_production',{})
    batch=rules.get('zhenzhen_production',{})
    batch_codes=batch.get('episodes',[])
    voice_preview=request.voice is not None and request.voice!=rules['voice']['profile_name']
    if voice_preview:
        codes=request.episodes or (batch_codes if request.voice==batch.get('voice') else production.get('voice_preview_episodes',{}).get(request.voice,[]))
        if not codes or any(code not in production.get('episodes',[])+batch_codes for code in codes):
            parser.error('请指定支持独立配音导出的新稿片号。')
    else:
        codes=request.episodes or rules.get('current_episodes',list(FILMS))
    if not all(code in FILMS or code in batch_codes for code in codes):
        raise SystemExit('请传入有效片号。省略片号时使用制作规则中本次选定的片目。')
    codes = list(dict.fromkeys(codes))
    recipes = rules.get('recut_recipes', {})
    new_codes = rules.get('new_production', {}).get('episodes', [])
    if any(code in recipes or code in new_codes or code in batch_codes for code in codes):
        from fresh_library import refresh
        from fresh_cut import build as build_recut
        from episode_production import build as build_new
        library = refresh(rules['media_roots'])
        for code in codes:
            if code in batch_codes:
                if request.voice and request.voice!=batch['voice']:
                    parser.error(f"第 {code} 条选用的配音角色是{batch['voice']}。")
                from q8_timeline import timeline
                from new_promo_render import render
                timeline(code,rules)
                render(code,rules,library)
            elif code in new_codes:
                build_new(code, rules, library, voice_name=request.voice)
            elif code in recipes:
                build_recut(code, rules, library, ROOT / recipes[code])
            else:
                build(code, rules)
        return
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda code: build(code, rules), codes))


if __name__ == '__main__':
    main()
