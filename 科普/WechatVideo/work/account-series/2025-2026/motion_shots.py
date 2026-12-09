"""Validate optional silent 30 fps insert clips and build an isolated HyperFrames film."""
import hashlib, html, json, re, shutil, subprocess, sys
from urllib.parse import quote
from pathlib import Path

def prepare(ep, stage=False, host=None):
    ep = Path(ep).resolve()
    manifest = ep / 'motion-canvas-shots.json'
    if not manifest.exists():
        return ([], 'none')
    obj = json.loads(manifest.read_text(encoding='utf-8-sig'))
    if not isinstance(obj, dict) or not isinstance(obj.get('shots'), list):
        raise ValueError('shots must be an array')
    if stage:
        host = 'HyperFrames'
    elif host is None:
        edition = ep / '风格断点.json'
        selected = json.loads(edition.read_text(encoding='utf-8-sig')).get('engine') if edition.exists() else None
        host = 'Remotion' if selected == 'Remotion' else 'HyperFrames'
    if host not in ('HyperFrames', 'Remotion'):
        raise ValueError('unsupported render host')
    specfile = ep / 'render-spec.json'
    if host == 'Remotion':
        frames = json.loads(specfile.read_text(encoding='utf-8-sig'))['frames']
    else:
        content = (ep / 'film/index.html').read_text(encoding='utf-8')
        main = re.search('<main\\b[^>]*data-duration=\\"([0-9.]+)\\"', content)
        if not main:
            raise ValueError('film duration not found')
        frames = round(float(main.group(1)) * 30)
    root = (ep / 'film/assets').resolve()
    digest = hashlib.sha256(manifest.read_bytes())
    probe = Path(__file__).resolve().parents[2] / 'hyperframes-tools/ffmpeg/bin/ffprobe.exe'
    shots = []
    for original in obj['shots']:
        s = dict(original) if isinstance(original, dict) else original
        if not isinstance(s, dict) or set(s) != {'asset', 'startFrame', 'durationFrames', 'x', 'y', 'width', 'height'}:
            raise ValueError('invalid shot fields')
        if not isinstance(s['asset'], str) or not s['asset'] or Path(s['asset']).is_absolute():
            raise ValueError('asset must be relative')
        s['asset'] = s['asset'].replace('\\', '/')
        asset = (root / s['asset']).resolve()
        if not asset.is_relative_to(root) or not asset.is_file() or asset.suffix.lower() != '.mp4':
            raise ValueError('asset must be an existing MP4 under film/assets')
        for key in ('startFrame', 'durationFrames', 'x', 'y', 'width', 'height'):
            if type(s[key]) is not int:
                raise ValueError(key + ' must be an integer')
        if s['startFrame'] < 0 or s['durationFrames'] <= 0 or s['startFrame'] + s['durationFrames'] > frames or (s['x'] < 0) or (s['y'] < 0) or (s['width'] <= 0) or (s['height'] <= 0) or (s['x'] + s['width'] > 1080) or (s['y'] + s['height'] > 1920):
            raise ValueError('shot outside film or canvas')
        info = json.loads(subprocess.check_output([str(probe), '-v', 'error', '-count_frames', '-show_streams', '-of', 'json', str(asset)]))['streams']
        video = [v for v in info if v['codec_type'] == 'video']
        if len(video) != 1 or any((v['codec_type'] == 'audio' for v in info)) or video[0].get('avg_frame_rate') != '30/1' or (video[0].get('r_frame_rate') != '30/1') or (int(video[0].get('nb_read_frames', 0)) < s['durationFrames']):
            raise ValueError('clip must have one 30 fps video, enough frames and no audio')
        with asset.open('rb') as source:
            for block in iter(lambda: source.read(1024 * 1024), b''):
                digest.update(block)
        shots.append(s)
    if stage and shots:
        dest = ep / 'encode/motion-film'
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(ep / 'film', dest, ignore=shutil.ignore_patterns('.hyperframes'))
        index = dest / 'index.html'
        content = index.read_text(encoding='utf-8')
        match = re.search('<(?:p|div)\\b(?=[^>]*data-track-kind="captions")[^>]*>', content)
        if not match:
            raise ValueError('caption insertion point not found')
        nodes = []
        used_tracks = [int(n) for n in re.findall('data-track-index="(\\d+)"', content)]
        first_track = max(used_tracks, default=-1) + 1
        for i, s in enumerate(shots):
            url = html.escape('assets/' + quote(s['asset'].replace('\\', '/'), safe='/'), quote=True)
            nodes.append(f'''<video class="clip" id="motion-insert-{i}" data-start="{s['startFrame'] / 30:.9f}" data-duration="{s['durationFrames'] / 30:.9f}" data-track-index="{first_track + i}" muted playsinline src="{url}" style="position:absolute;left:{s['x']}px;top:{s['y']}px;width:{s['width']}px;height:{s['height']}px;object-fit:fill;z-index:10"></video>''')
        content = content.replace('</style>', '[data-track-kind="captions"]{z-index:2147483647!important}</style>', 1)
        match = re.search('<(?:p|div)\\b(?=[^>]*data-track-kind=\\"captions\\")[^>]*>', content)
        content = content[:match.start()] + ''.join(nodes) + content[match.start():]
        index.write_text(content, encoding='utf-8')
    return (shots, digest.hexdigest())
if __name__ == '__main__':
    try:
        import argparse
        parser = argparse.ArgumentParser()
        parser.add_argument('episode')
        parser.add_argument('mode', nargs='?', choices=['stage'])
        parser.add_argument('--host', choices=['HyperFrames', 'Remotion'])
        args = parser.parse_args()
        shots, fingerprint = prepare(args.episode, args.mode == 'stage', args.host)
        print(json.dumps({'shots': shots, 'fingerprint': fingerprint}, ensure_ascii=False))
    except Exception as e:
        print('Motion Canvas: ' + str(e), file=sys.stderr)
        sys.exit(1)
