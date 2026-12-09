"""Render a v2 rewrite as a reviewable, locally stored sample."""
from runtime_paths import path as runtime_path
from caption_display import display_caption, display_captions, format_srt
from contextlib import ExitStack
import math
import json
import os
import sqlite3
import subprocess
import wave
from pathlib import Path
import re
import tempfile
import uuid
from time import monotonic

from benchmarks import probe, media
from matching import catalog, keywords, excluded_factory_media, eligible_factory_sha
from render import Speech, run, timestamp, styled_text, validate_unique_source_ranges
from store import BIN, DATA, ROOT, sha, atomic, production_voice
from factory_product_scope import MIN_SHOT_SECONDS


def _parent_source(path, digest):
    """Resolve vetted split/crop provenance to the underlying source timeline."""
    path = Path(path)
    index=DATA/'食品生产素材内容核查.json'
    if index.is_file():
        rows=json.loads(index.read_text(encoding='utf-8-sig')).get('items',[])
        matches=[r for r in rows if isinstance(r,dict) and str(r.get('sha256','')).lower()==digest.lower()
                 and Path(r.get('file') or '').resolve()==path.resolve() and (r.get('automatic_verification') or {}).get('cleanup')]
        if len(matches)>1:raise ValueError('自动清理来源记录不唯一')
        if matches:
            from source_caption_guard import verify_auto_cleanup
            cleanup=matches[0]['automatic_verification']['cleanup']
            verify_auto_cleanup(path,cleanup)
            source=Path(cleanup['source_path'])
            if source.resolve()==path.resolve():raise ValueError('自动清理来源循环')
            parent,offset=_parent_source(source,cleanup['source_sha256'])
            return parent,offset+float(cleanup['start_seconds'])
    ledger=path.parent/'来源记录.json'
    if ledger.is_file():
        from film_qc import _reviewed_owned_cut
        owned=_reviewed_owned_cut(path.resolve(),digest,Path(str(runtime_path('media_library') / '万物荟工厂')).resolve())
        if owned:
            return owned['parent_sha256'],float(owned['reviewed_span_seconds'][0])
    metadata = path.parent / '来源.json'
    if metadata.is_file():
        data = json.loads(metadata.read_text('utf-8-sig'))
        match = next((x for x in data.get('镜头', []) if isinstance(x, dict) and x.get('file') == path.name
                      and isinstance(x.get('start'), (int, float))), None)
        if match:
            archive = data.get('archive_evidence')
            if archive is not None:
                parent = str(archive.get('sha256') or '')
                start, end, length = float(match['start']), float(match['end']), float(archive['duration'])
                if (not re.fullmatch(r'[0-9a-f]{64}', parent) or not 0 <= start < end <= length+.1
                        or Path(str(archive.get('archive_path') or '')).drive.casefold() != 'i:'):
                    raise ValueError('拆镜存档的父指纹或原始时间范围无效：' + str(path))
                return parent, start
            original = Path(data.get('原片') or '')
            if not original.is_file():
                raise ValueError('拆镜的父原片不可用，无法核对重复区间：' + str(path))
            return sha(original), float(match['start'])
    # A registered derived cut carries its own identity and the source split.
    for side in path.parent.glob('*来源.json'):
        if side == metadata:
            continue
        try:
            doc = json.loads(side.read_text('utf-8-sig'))
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict) or doc.get('sha256') != digest or Path(doc.get('file') or '') != path:
            continue
        original = Path(doc.get('source') or '')
        if not original.is_file() or sha(original) != doc.get('source_sha256'):
            raise ValueError('裁切素材的父源校验失败：' + str(path))
        parent, offset = _parent_source(original, sha(original))
        return parent, offset + float(doc.get('source_start_seconds', 0))
    return digest, 0.0


def _run_factory(command, env, check_active=None):
    options = dict(creationflags=subprocess.CREATE_NO_WINDOW, env=env)
    if check_active is None:
        return subprocess.run(command, capture_output=True, timeout=1800, **options)
    check_active()
    deadline = monotonic() + 1800
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **options) as child:
        try:
            while True:
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(command,1800)
                try:
                    stdout, stderr = child.communicate(timeout=min(remaining,2))
                except subprocess.TimeoutExpired:
                    check_active()
                    continue
                check_active()
                return subprocess.CompletedProcess(command,child.returncode,stdout,stderr)
        except BaseException:
            if child.poll() is None:
                try:
                    subprocess.run(['taskkill.exe','/PID',str(child.pid),'/T','/F'],
                                   capture_output=True,timeout=15,creationflags=subprocess.CREATE_NO_WINDOW)
                except (OSError, subprocess.SubprocessError):
                    pass
                if child.poll() is None:
                    child.kill()
            raise


def _factory_render(folder, tmp, titles, focus, lines, cues, shots, kind='spoken', music=None, approved_narration=None, music_selection=None, *, sound_effects_enabled=True, check_active=None):
    """Pass vetted original clips and narration through WHFactory's actual engine."""
    factory = Path(os.environ.get('MIXCUT_MATRIX_WORKSPACE', str(ROOT))) / 'WHFactory'
    entry = factory / 'project/执行工厂混剪.cmd'
    adapter = factory / 'project/work/wanwuhui_1125/mixcut_adapter.py'
    rules = factory / 'project/work/wanwuhui_1125/制作规则.json'
    if not entry.is_file() or not adapter.is_file() or not rules.is_file():
        raise ValueError('现场混剪入口未安装，请先完成 WHFactory 配置')
    narration = tmp / 'narration.wav'
    fmt = None
    if kind == 'spoken' and approved_narration:
        narration=Path(approved_narration['master'])
        if not narration.is_file() or sha(narration)!=approved_narration['master_sha256']:
            raise ValueError('已试听干声发生变化')
    elif kind == 'spoken':
        with wave.open(str(narration), 'wb') as out:
            for _, audio, _, _ in cues:
                with wave.open(str(audio), 'rb') as source:
                    current = (source.getnchannels(), source.getsampwidth(), source.getframerate(), source.getcomptype())
                    if fmt is None:
                        fmt = current
                        if current[3] != 'NONE':
                            raise ValueError('现场混剪需要未压缩PCM配音')
                        out.setnchannels(current[0]); out.setsampwidth(current[1]); out.setframerate(current[2])
                    if current != fmt:
                        raise ValueError('配音格式不一致，请重新生成后重试')
                    out.writeframes(source.readframes(source.getnframes()))
    screens = _subtitle_screens(cues)
    if ''.join(''.join(x['text'].split()) for x in screens) != ''.join(display_caption(''.join(lines)).split()):
        raise ValueError('字幕拆分会改变原文，请检查空格或特殊字符')
    subtitles = []
    for index, screen in enumerate(screens):
        first = max(subtitles[-1]['last'] if subtitles else 0, round(screen['start'] * 25))
        last = math.ceil(screen['end'] * 25) if index == len(screens)-1 else round(screen['end'] * 25)
        if last <= first:
            raise ValueError('字幕过短，无法按现场25fps保留，请合并短句')
        subtitles.append({'text': screen['text'], 'first': first, 'last': last})
    specs = []
    elapsed = 0.0
    for index, shot in enumerate(shots):
        first = specs[-1]['last'] if specs else 0
        elapsed += shot['length']
        last = math.ceil(elapsed * 25) if index == len(shots)-1 else round(elapsed * 25)
        if last <= first:
            raise ValueError('镜头过短，无法按现场25fps保留')
        shot['frames'] = last - first
        required = (last-first)/25
        source_seconds = min(required, shot.get('available_duration', shot['source_duration']))
        if source_seconds / required < .69:
            raise ValueError('镜头不足现场最低慢放速度，请换镜或缩短：' + shot['file'])
        parent, offset = _parent_source(shot['file'], shot['sha'])
        clip_file, clip_sha, clip_start = shot['file'], shot['sha'], shot['start']
        # The factory renderer can apply reviewed crops directly in original
        # coordinates so the resulting film retains a verifiable source range.
        native_crop = (shot.get('crop') if (shot.get('cleanup') or {}).get('method') ==
                       'existing_reviewed_crop_or_interval' and shot.get('fit') != 'contain' else None)
        if (shot.get('crop') is not None and native_crop is None) or shot.get('fit') == 'contain':
            filters=[]
            if shot.get('crop') is not None:
                x,y,w,h=shot['crop']; filters.append(f'crop={w}:{h}:{x}:{y}')
            if shot.get('fit') == 'contain':
                filters.append('split[bg][fg];[bg]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=30:10[blur];[fg]scale=1080:1920:force_original_aspect_ratio=decrease[front];[blur][front]overlay=(W-w)/2:(H-h)/2,setsar=1')
            derived_dir = DATA / '现场预处理素材'
            derived_dir.mkdir(parents=True, exist_ok=True)
            derived = derived_dir / f'{uuid.uuid4().hex}.mp4'
            pending = derived_dir / f'.{uuid.uuid4().hex}.mp4'
            run([runtime_path('ffmpeg'),'-v','error','-ss',str(clip_start),'-i',clip_file,
                 '-t',str(source_seconds),'-an','-vf',','.join(filters),'-c:v','libx264',
                 '-crf','18','-pix_fmt','yuv420p',pending],cwd=tmp)
            os.replace(pending, derived)
            (derived_dir / (derived.stem + '来源.json')).write_text(json.dumps({
                'file': str(derived), 'sha256': sha(derived), 'source': clip_file,
                'source_sha256': clip_sha, 'source_start_seconds': clip_start,
                'source_end_seconds': clip_start + source_seconds,
                'crop': shot.get('crop'), 'fit': shot.get('fit')}, ensure_ascii=False, indent=2), encoding='utf8')
            offset += clip_start
            clip_file, clip_sha, clip_start = str(derived), sha(derived), 0.0
        spec = {'file': clip_file, 'sha256': clip_sha, 'start': clip_start,
                'end': clip_start + source_seconds, 'first': first, 'last': last,
                'original_sha256': parent, 'original_offset': offset}
        if native_crop is not None:
            spec['crop_area'] = native_crop
        if shot.get('label'):
            spec['label'] = shot['label']
        elif shot.get('reference'):
            spec['label'] = '同类食品工厂实拍参考'
        if kind == 'spoken':
            spec['footage_title'] = shot.get('footage_title') or spec.get('label') or '食品生产现场'
        specs.append(spec)
    if not specs or (subtitles and subtitles[-1]['last'] > specs[-1]['last']):
        raise ValueError('现场字幕与镜头时长不一致')
    validate_unique_source_ranges([
        {'source_sha':spec['original_sha256'], 'source_offset':spec['original_offset'],
         'start':spec['start'], 'length':spec['end'] - spec['start']} for spec in specs
    ])
    label = re.sub(r'[<>:\\|?*\x00-\x1f/]', '_', '－'.join(titles))[:28].strip(' .') or 'variant'
    dest = folder / ('v2_' + label + '_' + uuid.uuid4().hex[:8] + '.mp4')
    req = {'version': 1, 'title': ''.join(titles), 'title_lines': titles, 'focus': focus,
           'footage_frame_enabled': kind == 'spoken',
           'output_file': str(dest.resolve()),
           'source_text': ''.join(lines), 'subtitles': subtitles, 'shots': specs,
           'sound_effects_enabled': bool(sound_effects_enabled and kind == 'spoken')}
    if kind == 'spoken':
        req['narration'] = str(narration.resolve())
        if sound_effects_enabled:
            from voice_timeline import sense_timestamps
            timing=sense_timestamps(narration) or {}
            tokens=timing.get('tokens',[]); times=timing.get('timestamps',[])
            word_cues=[]
            if len(tokens)==len(times):
                source=''.join(lines)
                dynamic=[]
                for match in re.finditer(r'([\u4e00-\u9fff])不\1|([\u4e00-\u9fff])不[\u4e00-\u9fff]{0,2}\2|为什么|怎么办|哪些|哪几|是否|有没有|能不能|行不行',source):dynamic.append(match.group())
                for match in re.finditer(r'(?:第一|第二|第三|首先|其次|最后|一是|二是|三是|包括|比如|例如|分别是|一方面|另一方面)',source):dynamic.append(match.group())
                for term in dict.fromkeys([focus,*dynamic,'违规','扣货','退货','风险','合规','标签','成分','证书']):
                    if not term or term not in ''.join(lines):continue
                    for i in range(len(tokens)-len(term)+1):
                        if ''.join(tokens[i:i+len(term)])==term:
                            stamp=float(times[i])
                            if math.isfinite(stamp) and 0<=stamp<specs[-1]['last']/25:
                                word_cues.append({'frame':round(stamp*25),'text':term})
            req['sound_effects_word_cues']=word_cues
        if music:
            req['bgm'] = str(music)
            if music_selection:
                if sha(Path(music)) != music_selection.get('track_sha256'):
                    raise ValueError('配乐选择记录与实际文件指纹不符')
                req['music_sha256']=music_selection['track_sha256']
                req['music_bpm']=music_selection.get('bpm_estimate')
        else:
            req['audio_mode'] = 'voice_only'
    else:
        req['audio_mode'] = 'silent'
        if kind == 'fixed':
            req['title_persistent'] = True
    request = tmp / 'factory-request.json'
    request.write_text(json.dumps(req, ensure_ascii=False, indent=2), encoding='utf8')
    child_env = dict(os.environ)
    child_env['MIXCUT_MATRIX_WORKSPACE'] = str(ROOT)
    child_env['MIXCUT_CONTENT_MODULES'] = str(Path(__file__).resolve().parent)
    child_env['MIXCUT_CONTENT_DATA'] = str(DATA)
    from script_pipeline import DraftAbandoned
    command = ['cmd.exe', '/d', '/c', str(entry), '--python', str(adapter), '--request', str(request)]
    try:
        process = _run_factory(command,child_env,check_active)
    except DraftAbandoned:
        dest.unlink(missing_ok=True)
        dest.with_suffix('.srt').unlink(missing_ok=True)
        raise
    output = process.stdout.decode('utf8', 'replace')
    records = []
    for line in output.splitlines():
        try:
            value = json.loads(line)
            if isinstance(value, dict): records.append(value)
        except ValueError:
            continue
    errors = [x for x in records if x.get('type') == 'error']
    result = next((x for x in reversed(records) if x.get('type') == 'result'), None)
    if process.returncode or not result:
        raise ValueError('现场混剪失败：' + (str(errors[-1].get('message')) if errors else process.stderr.decode('utf8', 'replace')[-800:] or output[-800:]))
    if Path(result['file']).resolve() != dest.resolve() or not dest.is_file() or sha(dest) != result.get('sha256'):
        raise ValueError('现场混剪返回的成片路径或SHA不符')
    subtitle_file = Path(result['subtitle_file']) if result.get('subtitle_file') else None
    if subtitles and (subtitle_file is None or subtitle_file.resolve() != dest.with_suffix('.srt').resolve() or not subtitle_file.is_file() or subtitle_file.read_text(encoding='utf8') != format_srt(subtitles)):
        raise ValueError('现场字幕文件缺失或与实际字幕不一致')
    proof = json.loads(Path(result['manifest']).read_text('utf-8-sig'))
    if kind == 'spoken':
        rendered_shots = proof.get('shots') or []
        if len(rendered_shots) != len(shots) or any(not row.get('footageFrame') for row in rendered_shots):
            raise ValueError('现场混剪缺少逐镜实拍画框记录')
        for shot, rendered in zip(shots, rendered_shots):
            shot['footageFrame'] = rendered['footageFrame']
    voice_evidence = None
    voice_identity = None
    if kind == 'spoken' and approved_narration:
        voice_evidence=Path(approved_narration['evidence'])
        if sha(voice_evidence)!=approved_narration['evidence_sha256']:
            raise ValueError('已试听配音凭据发生变化')
        voice_identity=approved_narration['voice_identity']
    elif kind == 'spoken':
        source = tmp / '配音逐句验收.json'
        evidence = json.loads(source.read_text('utf-8-sig'))
        stage = Path(proof['stage']).resolve()
        if stage != Path(result['manifest']).resolve().parent:
            raise ValueError('现场配音验收目录与成片记录不一致')
        voice_evidence = stage / '配音逐句验收.json'
        atomic(voice_evidence, json.dumps(evidence, ensure_ascii=False, indent=2))
        voice_identity = evidence.get('voice_identity')
    return {'audio': proof.get('audio'), 'audio_correlations': proof.get('audio_correlations'), 'loudness': proof.get('loudness'), 'file': str(dest), 'seconds': specs[-1]['last']/25, 'shots': shots,
            'cues': [{'text': c[0], 'start': c[2], 'end': c[3]} for c in cues],
            'subtitles': screens, 'subtitle_file': str(subtitle_file) if subtitle_file else None, 'subtitle_sha256': sha(subtitle_file) if subtitle_file else None, 'kind': kind, 'sha256': result['sha256'],
            'factory_manifest': result.get('manifest'), 'voice_evidence': str(voice_evidence) if voice_evidence else None,
            'voice_evidence_sha256': sha(voice_evidence) if voice_evidence else None,
            'voice_identity': voice_identity, 'footage_frame_required': kind == 'spoken',
            'sound_effects_enabled':bool(sound_effects_enabled and kind == 'spoken'), 'engine': 'WHFactory'}


def _escape(s):
    return str(s).replace('\\', '＼').replace('{', '｛').replace('}', '｝').replace('\n', ' ')


def _title(lines, focus):
    result = []
    highlighted = False
    for line in lines:
        line = _escape(line)
        word = _escape(focus) if focus else ''
        if word and not highlighted and word in line:
            line = line.replace(word, r'{\c&H00D7FF&}' + word + r'{\c&HFFFFFF&}', 1)
            highlighted = True
        result.append(line)
    return r'\N'.join(result)


def _subtitle_screens(cues):
    """Keep each subtitle on one line within its measured speech or screen interval."""
    from voice_timeline import split_spoken_clauses
    screens = []
    for text, _, start, end in cues:
        # Prefer a complete spoken clause to an arbitrary mid-word screen break.
        phrases = []
        for clause in split_spoken_clauses(text, '，。！？；：、!?;'):
            if not clause:
                continue
            if phrases and len(phrases[-1]) + len(clause) <= 18 and phrases[-1][-1] not in '。！？!?':
                phrases[-1] += clause
            elif len(clause) <= 22:
                phrases.append(clause)
            else:
                phrases.extend(styled_text(clause, 22).split(r'\N'))
        total = sum(len(phrase) for phrase in phrases)
        consumed = 0
        for phrase in phrases:
            if not phrase:
                continue
            since = start + (end - start) * consumed / total
            consumed += len(phrase)
            until = end if consumed == total else start + (end - start) * consumed / total
            screens.append({'text': phrase, 'start': since, 'end': until})
    for screen, text in zip(screens, display_captions([screen['text'] for screen in screens])):
        screen['text'] = text
    return screens


def _external_shot(item):
    if item.get('source_kind') == 'external' or item.get('origin') == 'external' or '网络素材' in str(item.get('file') or '') or '参考来源' in str(item.get('text') or ''):
        return True
    metadata=Path(item.get('file') or '').parent/'来源.json'
    try:
        source=json.loads(metadata.read_text('utf-8-sig'))
        return source.get('来源') in ('抖音','小红书')
    except (OSError,ValueError,TypeError,AttributeError):
        return False


def _available_start(item, length, allowed=None):
    """Find a non-overlapping source interval, including later parts of a clip."""
    first=float(item['start']); last=float(item['end'])-max(MIN_SHOT_SECONDS,length*.75)
    if last+0.001 < first: return None
    start=first
    while start <= last+0.001:
        if allowed is None or allowed(item,start,length): return start
        start += 1.0
    return None


def _local_speech_segments(cues, minimum=3.0, maximum=5.0):
    """Fit cuts to timed subtitle breaks while reserving enough time for the last shot."""
    from bisect import bisect_left
    screens = _subtitle_screens(cues)
    if not screens:
        return []
    fps = 25
    end_frame = math.ceil(screens[-1]['end'] * fps)
    shortest, longest = round(minimum * fps), round(maximum * fps)
    count = max(math.ceil(end_frame / longest), round(end_frame / ((shortest + longest) / 2)), 1)
    if end_frame >= shortest:
        count = max(math.ceil(end_frame / longest), min(count, end_frame // shortest))
    # A clip between five and six seconds cannot fit two full three-second shots.
    shortest = min(shortest, end_frame // count)
    breaks = {round(s[key] * fps) for s in screens for key in ('start', 'end')}
    boundaries = [0]
    for index in range(1, count):
        remaining = count - index
        low = max(boundaries[-1] + shortest, end_frame - remaining * longest)
        high = min(boundaries[-1] + longest, end_frame - remaining * shortest)
        ideal = min(high, max(low, round(index * end_frame / count)))
        eligible = sorted(frame for frame in breaks if low <= frame <= high)
        boundaries.append(min(eligible, key=lambda frame: abs(frame - ideal)) if eligible else ideal)
    boundaries.append(end_frame)
    text = ''.join(s['text'] for s in screens)
    midpoints = [(s['start'] + (i + .5) * (s['end'] - s['start']) / len(s['text'])) * fps
                 for s in screens for i in range(len(s['text']))]
    return [{'start': a / fps, 'end': b / fps,
             'text': text[bisect_left(midpoints, a):bisect_left(midpoints, b)]}
            for a, b in zip(boundaries, boundaries[1:])]


def _company_sentence(text):
    return bool(re.search(r'本厂|我厂|自家工厂|自有工厂|万物荟.{0,12}(?:工厂|车间|资质)|(?:我们|我司|本公司)(?:能|会|有|的|可以|提供|帮|做|公司)',text))


def _local_cue_coverage(segment, cues):
    covered=[index for index,(_,_,start,end) in enumerate(cues)
             if segment['start'] < end-.001 and start < segment['end']-.001]
    return covered, any(_company_sentence(cues[index][0]) for index in covered)


def _near_duplicate_frames(candidate, previous):
    if len(candidate)!=3 or len(previous)!=3 or any(len(x)!=4096 for x in (*candidate,*previous)):
        raise ValueError('画面近重复核对帧不完整')
    return sum(any(sum(abs(a-b) for a,b in zip(x,y))/4096 < 4 for y in previous) for x in candidate)>=2


def _source_has_motion(item, start, length):
    """Check the source interval at the same playback speed as the film."""
    speed = min(length, item['end']-start) / length
    filters = [f'setpts=PTS/{speed:.8f}']
    if item.get('crop'):
        x,y,w,h=item['crop']
        filters.append(f'crop={w}:{h}:{x}:{y}')
    filters.append('freezedetect=n=-55dB:d=1.0')
    flags = getattr(subprocess,'CREATE_NO_WINDOW',0)
    process = subprocess.run([str(runtime_path('ffmpeg')),'-nostdin','-v','info','-ss',str(start),
        '-i',str(item['file']),'-t',str(length),'-vf',','.join(filters),'-an','-f','null','-'],
        capture_output=True, timeout=60, creationflags=flags)
    return process.returncode == 0 and b'freeze_start:' not in process.stderr


def _nutrition_packaging(spec):
    spoken = ' '.join(str(spec.get(key) or '') for key in ('line', 'description', '_spoken_context'))
    return bool(re.search(r'营养(?:成分)?表|营养标签', spoken)
                or ('表头' in spoken and re.search(r'条粉|条包|每条|每份|营养', spoken)))


def _local_pick(spec, items, length, allowed, product, rank_extra=None, reserve_owned=False):
    """Rank only preverified local visual intervals; no search or download."""
    from network_shots import terms
    from factory_product_scope import classify_scene
    line=str(spec.get('line') or spec.get('description') or '')
    own_claim=bool(spec.get('_own_required'))
    context=spec.get('_spoken_context') or line
    nutrition_packaging=_nutrition_packaging(spec)
    stick_powder=bool(re.search(r'条粉|条包|粉剂小袋',line))
    business_advice=(spec.get('stage')=='ecommerce' and
                     bool(re.search(r'平台|上架|类目|开店|备货|备首批货|卖得好|第一批货',context)))
    query=terms(line);ranked=[]
    requested_labels=classify_scene(line)
    needed_stages=set(requested_labels.get('stage_tags', ()))
    for item in items.values():
        if item.get('source_kind')=='owned' and _external_shot(item):continue
        if own_claim and item.get('source_kind')!='owned':continue
        if reserve_owned and not own_claim and item.get('source_kind')=='owned':continue
        warehouse=item.get('source_kind')=='warehouse'
        if warehouse and not re.search(r'保税仓|入仓|出仓|清关|报关|跨境物流|保税|入库|海关', context + line): continue
        if item.get('source_kind') not in ('owned','external','warehouse'):continue
        if _external_shot(item) and not item.get('_eligible_verified') and not eligible_factory_sha(item['sha']):continue
        frames=item.get('visual_frames') or []
        if len(frames)<3:continue
        start=_available_start(item,length,allowed)
        if start is None:continue
        positive=item.get('positive_description')
        if isinstance(positive,list): positive='；'.join(str(x) for x in positive)
        def affirmative(value):
            return '；'.join(part for part in re.split(r'[，。；;\n]+',str(value or ''))
                            if part and not re.search(r'没有|未见|未发现|未能|看不|不能|无法|不确定|未知|并非|不是|未显示|未出现|疑似|可能|似乎',part))
        description=affirmative(positive)
        if not description:continue
        stick_packaging=bool('粉剂／条包封口' in (item.get('process_tags') or ())
                             or re.search(r'条包|条袋|小袋|粉包|(?:条形|长条|条状).{0,6}(?:包|袋)',description))
        powder_labeling=('粉剂' in (item.get('dosage_tags') or ()) or bool(re.search(r'粉剂|粉包|粉末', description))) and bool(re.search(r'贴标|贴瓶标|贴标签',description))
        packaging_illustration=nutrition_packaging and (stick_packaging or powder_labeling)
        if nutrition_packaging and not packaging_illustration:continue
        if stick_powder and not (stick_packaging or packaging_illustration):continue
        explicit_objects=('硬胶囊','软胶囊','玻璃瓶','纸盒','温度探头','粉料','混料','实验室','色谱仪')
        # A spoken product name does not establish the contents of an opaque
        # bottle. Require the specific form only when the sentence describes
        # its visible appearance, not when illustrating production or stock.
        form_visual=bool(re.search(r'外观|形状|长什么|颜色|看.{0,5}(?:胶囊|片剂)',line))
        requested_objects=[word for word in explicit_objects if word in line and
                           (word not in ('硬胶囊','软胶囊') or form_visual)]
        if requested_objects and not all(word in description for word in requested_objects):continue
        actions=(('灌装','填充'),('贴标',),('开合','打开','开盒'),('搅拌',),('安装','装入'),('进样',))
        if any(any(word in line for word in group) and not any(word in description for word in group) for group in actions):continue
        relevance=len(query & terms(description))
        verified_context=affirmative(item.get('verified_context'))
        same_product=bool(product and (product in item.get('dosage_tags', ()) or product in description or product in verified_context))
        matching_stages=needed_stages & set(item.get('stage_tags', ()))
        stage_words=('原料','配料','粉料','投料','称量','称重','留样','取样','样本','混料','分料')
        same_stage=bool(spec.get('_ingredient_context') and any(word in verified_context for word in stage_words))
        if product and product in line and form_visual and not same_product:continue
        bottling_context=bool(re.search(r'备货|首批货|第一批货|成品|装瓶|生产出来',line)
                              and re.search(r'瓶|灌装',description))
        paperwork_context=bool(re.search(r'上架资料|平台.*资料|资料.*上架',context) and re.search(r'检验|检测|文件|资料|记录|核对|实验室|样品|留样',description))
        inventory_context=bool(business_advice and re.search(r'成品|装箱|包装|输送带|瓶|库存|样品柜|留样',description))
        if product and product in line and not (same_product or bottling_context or paperwork_context or
                                                (business_advice and (own_claim or inventory_context))):
            continue
        if not (relevance or same_product or same_stage or matching_stages or own_claim or bottling_context or paperwork_context or inventory_context or warehouse or packaging_illustration):
            continue
        diversity,used_at=rank_extra(item,start,length) if rank_extra else (0,'')
        ranked.append((relevance+3*int(same_product)+2*int(same_stage)+4*len(matching_stages)+8*int(bottling_context)+3*int(paperwork_context)+int(inventory_context),diversity,used_at,
                       {**item,'_match_context':'同剂型' if same_product else '原料环节' if same_stage else '口播相关'},start))
    if not ranked:
        needed = []
        if stick_powder or nutrition_packaging: needed.append('条包粉剂或条形小袋包装实拍' + ('，也可用同剂型贴标实拍' if nutrition_packaging else ''))
        if own_claim: needed.append('与口播动作对应的本厂实拍')
        raise ValueError('本地已核画面不足，无法为口播匹配镜头：'+line + ('；缺少'+'、'.join(needed) if needed else ''))
    best=max((x[0],x[1]) for x in ranked)
    _,_,_,item,start=min((x for x in ranked if (x[0],x[1])==best),key=lambda x:(x[2],str(x[3]['sha'])))
    return item,start


class MaterialVerificationRequired(ValueError):
    pass


def _missing_terms(spec, product):
    """Use short subject/action terms, rather than searching a narration sentence."""
    context = str(spec.get('line') or spec.get('description') or '')
    words = []
    if _nutrition_packaging(spec) or re.search(r'条粉|条包|粉剂小袋|条形小袋', context):
        words.extend(('益生菌条包生产车间', '固体饮料条包 生产线', '保健品条包包装', '粉剂条包机'))
    if not words:
        words.extend((product + term) for term in ('灌装','贴标','装瓶','混料','投料','装箱','生产线','包装','称量','留样')
                     if term in context)
    if not words and product:
        words.append(product + '生产线')
    return list(dict.fromkeys(words))


def _replenish_round(db, approval, spec, product, reason, on_stage):
    from script_pipeline import colleague_workstation
    if colleague_workstation():
        return False
    from factory_replenish import replenish_batch
    db.execute('''CREATE TABLE IF NOT EXISTS material_render_rounds (
                  approval TEXT, round INTEGER, keywords TEXT NOT NULL, limit_count INTEGER NOT NULL,
                  phase TEXT NOT NULL, PRIMARY KEY(approval,round))''')
    rows = db.execute('SELECT round,keywords,limit_count,phase FROM material_render_rounds WHERE approval=? ORDER BY round',
                      (approval,)).fetchall()
    if any(row[3]=='abandoned' for row in rows):
        raise ValueError('该稿已放弃，补素材停止')
    incomplete = next((row for row in rows if row[3] != 'completed'), None)
    if incomplete:
        number, keywords, _, _ = incomplete
        keywords = json.loads(keywords)
    else:
        if len(rows) >= 2 or spec.get('_own_required'):
            return False
        searched = {word for row in rows for word in json.loads(row[1])}
        if len(rows) == 0:
            keywords = _missing_terms(spec, product)[:2]
        else:
            keywords = [word for word in _missing_terms(spec, product) if word not in searched][:2]
        if not keywords:
            return False
        number = len(rows) + 1
        with db:
            db.execute('INSERT INTO material_render_rounds VALUES(?,?,?,?,?)',
                       (approval, number, json.dumps(keywords, ensure_ascii=False), 0, 'searching'))  # limit_count kept for old rows; 0 = all results
    if on_stage: on_stage('补素材', f'第 {number} 轮，搜索：' + '、'.join(keywords))
    report = replenish_batch(keywords=keywords, job_id='render-'+approval+'-'+str(number),
                             on_progress=(lambda message: on_stage('补素材', message)) if on_stage else None)
    if report.get('verification_required'):
        with db:
            db.execute("UPDATE material_render_rounds SET phase='verification_required' WHERE approval=? AND round=? AND phase!='abandoned'",
                       (approval, number))
        raise MaterialVerificationRequired('抖音补素材等待人工验证；' + reason)
    phase = report.get('phase')
    if phase != 'completed':
        raise ValueError(reason + '；补素材中止：' + str(report.get('error') or phase or '未完成'))
    with db:
        db.execute("UPDATE material_render_rounds SET phase='completed' WHERE approval=? AND round=? AND phase!='abandoned'",
                   (approval, number))
    if on_stage: on_stage('补素材', f'第 {number} 轮完成，详见 ' + str(report.get('checkpoint') or '补素材批次'))
    return True


def _pick(spec, items, used, length, db, allowed=None):
    from visual_index import is_library_footage
    explicit = str(spec.get('file') or '')
    text = str(spec.get('description') or spec.get('cue') or '')
    # External clips must not serve as evidence of this company's premises or credentials.
    proof = _company_sentence(str(spec.get('line') or ''))
    def external(item):
        return _external_shot(item)
    if explicit:
        path = Path(explicit).resolve(strict=True)
        digest = sha(path)
        if excluded_factory_media(path, digest):
            raise ValueError('该素材不属于食品或保健食品工厂选镜范围：' + explicit)
        source_kind = 'external' if _external_shot({'file':str(path)}) else 'owned'
        if not is_library_footage(path, source_kind):
            raise ValueError('指定视频不属于 E 盘工厂实拍素材：' + explicit)
        if _external_shot({'file':str(path)}) and not eligible_factory_sha(digest):
            raise ValueError('该网络镜头缺少食品范围和清理核查证据：' + explicit)
        candidates = [x for x in items.values() if Path(x['file']).resolve() == path]
        if any(external(x) for x in candidates) and not eligible_factory_sha(digest):
            raise ValueError('该参考镜头缺少食品范围和清理核查证据：' + explicit)
        if proof and (_external_shot({'file':str(path)}) or any(external(x) for x in candidates)):
            raise ValueError('参考来源画面不能作为本厂场所或资质的证明：' + explicit)
        wanted = float(spec.get('source_start', 0))
        candidates = [x for x in candidates if x['start'] <= wanted < x['end']]
        if not candidates:
            root = Path(str(runtime_path('media_library'))).resolve()
            if not path.is_relative_to(root):
                raise ValueError('指定视频不在可用素材库：' + explicit)
            duration, tracks = probe(path)
            digest = sha(path)
            if 'video' not in tracks or db.execute('SELECT 1 FROM refs WHERE id=?', (digest,)).fetchone():
                raise ValueError('指定文件不是可用素材视频：' + explicit)
            if not 0 <= wanted < duration:
                raise ValueError('指定素材起点超出视频：' + explicit)
            candidates = [{'id': digest + '@full', 'file': str(path), 'sha': digest, 'start': 0, 'end': duration, 'text': path.stem}]
        chosen = max(candidates, key=lambda x: x['end'])
        if allowed and not allowed(chosen, wanted, length):
            raise ValueError('指定镜头与本片或同批次已有镜头重复，请更换素材')
        return chosen, wanted
    raise ValueError('自动镜头须使用已核本地素材索引')


def _recent_ranges(db):
    """Read used source intervals from completed films, newest first."""
    try:
        rows = db.execute('SELECT data FROM script_batches').fetchall()
    except sqlite3.Error:
        return []
    used = []
    for row in rows:
        try:
            batch = json.loads(row[0])
            for item in batch.get('items', []):
                film = item.get('film') or {}
                for span in film.get('source_ranges') or []:
                    if all(k in span for k in ('parent', 'start', 'end')):
                        used.append({**span, 'used_at': film.get('rendered_at') or batch.get('created_at') or ''})
        except (TypeError, ValueError, KeyError):
            continue
    return sorted(used, key=lambda x: x['used_at'], reverse=True)


def render_variant(db, ref, cfg, variant, output_dir=None, *, reserved=None, on_stage=None, check_active=None):
    v2 = ref.get('v2') or {}
    kind = v2.get('kind')
    if kind not in ('fixed', 'spoken', 'subtitles'):
        raise ValueError('请选择固定标题、口播或字幕片型')
    if kind == 'spoken':
        variant = dict(variant)  # Do not mutate the approved script or its decision.
        variant['voice'] = production_voice(db, variant.get('voice') or v2.get('voice'))
    titles = variant.get('title_lines') or []
    allowed_lines = (1,2) if (variant.get('approval') or {}).get('source')=='feishu' else (2,)
    if len(titles) not in allowed_lines or not all(isinstance(s, str) and s.strip() for s in titles):
        raise ValueError('顶部标题须为非空的两行')
    lines = variant.get('lines') or []
    if kind != 'fixed' and (not lines or not all(isinstance(x, str) and x.strip() for x in lines)):
        raise ValueError('请填写逐屏字幕或逐句口播')
    specs = [({'description': s} if isinstance(s, str) else s) for s in (variant.get('shots') or [])]
    if kind == 'spoken':
        specs = [{'description': line} for line in lines]
    if not specs:
        raise ValueError('请填写配画面建议')
    target = float(variant.get('duration') or v2.get('duration') or ref.get('duration') or 0)
    if kind != 'spoken' and target <= 0:
        target = sum(float(s.get('duration') or (float(s.get('end', 0)) - float(s.get('start', 0)))) for s in specs)
    if kind != 'spoken' and not 0 < target <= 60:
        raise ValueError('请设置不超过 60 秒的有效时长')
    folder = Path(output_dir) if output_dir else DATA / '样片'
    folder.mkdir(parents=True, exist_ok=True)
    from visual_index import local_visual_catalog, refresh_assets
    inventory = refresh_assets(db, cfg)
    if on_stage: on_stage('选镜', '素材库增量扫描：' + json.dumps(inventory, ensure_ascii=False))
    has_manual = any(s.get('file') or s.get('segments') for s in specs)
    all_manual = all(s.get('file') or s.get('segments') for s in specs)
    def load_items():
        return {} if all_manual else {key:{**item,'_eligible_verified':True}
            for key,item in local_visual_catalog(db, cfg).items()
            if not _external_shot(item) or eligible_factory_sha(item['sha'])}
    items = load_items()
    manual_items = catalog(db, cfg, include_ungrouped=True) if has_manual else {}
    used, shots, cues = [], [], []
    origin_cache = {}
    scene_cache = {}
    motion_cache = {}
    this_film = []
    recent = _recent_ranges(db)
    def source_range(item, start, length):
        key = (str(item['file']), item['sha'])
        if key not in origin_cache:
            origin_cache[key] = _parent_source(*key)
        parent, offset = origin_cache[key]
        a=offset + start
        b=a + min(length, item['end'] - start)
        uses=sum(1 for x in recent if x['parent']==parent and a<x['end'] and x['start']<b)
        return {'file':key[0], 'sha':key[1], 'parent':parent, 'start':a, 'end':b, 'reuse_count':uses,
                'observation_id':item.get('id'), 'scene_description':str(item.get('positive_description') or ''),
                'local_start':start,'local_end':start+min(length,item['end']-start)}
    def allowed(item, start, length, *, include_recent=True):
        selected = source_range(item, start, length)
        # Adjacent reuse of one parent is conservatively treated as the same
        # scene; later nonoverlapping intervals may be selected again.
        if this_film and this_film[-1]['parent']==selected['parent']:
            return False
        for old in this_film:
            if old['parent']==selected['parent'] and (old.get('observation_id')==selected.get('observation_id') or
                    not old.get('scene_description') or old['scene_description']==selected['scene_description']):
                return False
        return not any(x['parent'] == selected['parent'] and
                       selected['start'] < x['end'] - .001 and x['start'] < selected['end'] - .001
                       for x in (*this_film, *(reserved or [])))

    def rank_extra(item,start,length):
        from network_shots import terms
        span=source_range(item,start,length)
        last=terms(this_film[-1].get('scene_description','')) if this_film else set()
        current=terms(item.get('positive_description') or '')
        diversity=1-(len(last & current)/max(1,len(last | current))) if last else 1.0
        last_used=max((r['used_at'] for r in recent if r['parent']==span['parent'] and
                       span['start']<r['end'] and r['start']<span['end']),default='')
        return round(diversity,4),last_used

    def same_selected_picture(item,start,length):
        """Reject near-identical sampled frames even across unlinked file aliases."""
        if not this_film:return False
        def frames(file,a,b):
            key=(str(file),round(a,3),round(b,3))
            if key not in scene_cache:
                samples=[]
                for fraction in (.2,.5,.8):
                    command=[str(runtime_path('ffmpeg')),'-nostdin','-v','error','-ss',str(a+(b-a)*fraction),'-i',str(file),
                             '-frames:v','1','-vf','scale=64:64,format=gray','-f','rawvideo','-']
                    process=subprocess.run(command,capture_output=True,timeout=60,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                    if process.returncode or len(process.stdout)!=4096:raise ValueError('无法核对候选画面是否重复')
                    samples.append(process.stdout)
                scene_cache[key]=samples
            return scene_cache[key]
        candidate=frames(item['file'],start,start+min(length,item['end']-start))
        for old in this_film:
            previous=frames(old['file'],old['local_start'],old['local_end'])
            if _near_duplicate_frames(candidate,previous):return True
        return False

    def moving_source(item, start, length):
        source_duration = min(length, item['end']-start)
        key = (item['file'], round(start,3), round(length,3), round(source_duration,3))
        if key not in motion_cache:
            motion_cache[key] = _source_has_motion(item,start,length)
        return motion_cache[key]

    with ExitStack() as stack, tempfile.TemporaryDirectory(dir=folder) as temp:
        tmp = Path(temp)
        approved_narration = None
        if kind == 'spoken':
            if on_stage: on_stage('配音')
            from approved_narration import load_approved_narration
            approved_narration = load_approved_narration(variant, tmp)
            if approved_narration:
                cues = approved_narration['cues']
                evidence=json.loads(Path(approved_narration['evidence']).read_text(encoding='utf-8-sig'))
                if variant['voice'] != evidence.get('voice'):
                    raise ValueError('已试听配音与本批实际音色不一致')
                with wave.open(approved_narration['master'],'rb') as original:
                    cursor = original.getnframes()/original.getframerate()
            else:
                speech = Speech(stack)
                from voice_timeline import record_sentences
                cues = record_sentences(speech, variant['voice'], lines, tmp,
                                        reviewed_registry=DATA / '已审核逐句配音.json',
                                        sentence_seeds=variant.get('_sentence_seeds'))
                cursor = cues[-1][3]
            # Creative complete-script factory films follow their actual narration;
            # reference duration is not a hard ceiling for this original format.
            creative_spoken = v2.get('style') == 'creative' and bool(variant.get('stage'))
            if cursor > 60.05 or (not creative_spoken and target and cursor > target + 0.15):
                raise ValueError(f'实际配音 {cursor:.1f} 秒，超过目标 {min(target or 60, 60):.1f} 秒；请精简口播后重试。')
            duration = cursor
        else:
            duration = target
            if kind == 'subtitles':
                for i, line in enumerate(lines):
                    cues.append((line, None, duration*i/len(lines), duration*(i+1)/len(lines)))
        if on_stage: on_stage('选镜')
        weights = [float(s.get('duration') or (float(s.get('end', 0))-float(s.get('start', 0))) or 1) for s in specs]
        if any(w <= 0 for w in weights):
            raise ValueError('镜头时长须大于零')
        # For one shot per speech line, align edits to the measured narration.
        # Source lines may cross sentence boundaries. Map their text positions to
        # the measured sentence timeline without cutting the recorded audio.
        if kind == 'spoken' and len(lines) == len(specs):
            def line_time(offset):
                position = 0
                for text, _, start, end in cues:
                    if offset <= position + len(text):
                        return start + (end-start) * (offset-position) / len(text)
                    position += len(text)
                return duration
            offsets = [0]
            for line in lines: offsets.append(offsets[-1] + len(line))
            boundaries = [line_time(x) for x in offsets]
            lengths = [b-a for a,b in zip(boundaries,boundaries[1:])]
        else:
            lengths = [duration*w/sum(weights) for w in weights]
        # A sentence can span several verified shots without changing its audio
        # or subtitles. Segment weights divide only that sentence's interval.
        expanded = []
        for i, (spec, length) in enumerate(zip(specs, lengths)):
            line = lines[i] if len(lines) == len(specs) else ''
            segments = spec.get('segments')
            if segments:
                if not isinstance(segments, list) or any(not isinstance(x, dict) or not x.get('file') for x in segments):
                    raise ValueError('逐句镜头须提供有效素材文件')
                weights = [float(x.get('weight', 1)) for x in segments]
                if any(not math.isfinite(w) or w <= 0 for w in weights):
                    raise ValueError('逐句镜头权重须为正数')
                for segment, weight in zip(segments, weights):
                    item = {k: v for k, v in spec.items() if k != 'segments'}
                    item.update({k: segment[k] for k in ('file', 'source_start', 'crop', 'fit', 'label') if k in segment})
                    item['line'] = line
                    item.setdefault('stage',variant.get('stage'))
                    expanded.append((item, length * weight / sum(weights)))
            else:
                item={**spec, **({'line':line} if line else {})}
                item.setdefault('stage',variant.get('stage'))
                expanded.append((item, length))
        if kind == 'spoken' and not has_manual:
            segments = _local_speech_segments(cues)
            display_words = ''.join(display_caption(''.join(lines)).split())
            if not segments or ''.join(''.join(x['text'].split()) for x in segments) != display_words:
                raise ValueError('本地自动分镜未完整保留口播')
            segments[0]['start'] = 0.0
            segments[-1]['end'] = duration
            expanded=[]
            for si,segment in enumerate(segments):
                covered,own_required=_local_cue_coverage(segment,cues)
                nearby=''.join(x['text'] for x in segments[max(0,si-1):min(len(segments),si+2)])
                expanded.append(({'line':segment['text'],'description':segment['text'],'stage':variant.get('stage'),
                                  '_cue_indices':covered,'_own_required':own_required,
                                  '_spoken_context':''.join(cues[ci][0] for ci in covered),
                                  '_ingredient_context':bool(re.search(r'成分|原料|配料',nearby))},
                                 segment['end']-segment['start']))
        product=next((x for x in ('硬胶囊','软胶囊','胶囊','粉剂','片剂') if x in ''.join(lines)), '')
        planned=None
        if kind == 'spoken' and not has_manual:
            # Solve the whole sequence before rendering; a locally best early
            # shot must not consume the only later company-proof footage.
            planned=[]; attempts=[0]; last_error=['本地已核画面不足']; deepest=[-1]
            elapsed_selection=0.0
            def solve(index):
                if index==len(expanded):return True
                if attempts[0]>=5000:return False
                spec,length=expanded[index];remaining=dict(items)
                future_lengths=[d for s,d in expanded[index+1:] if s.get('_own_required')]
                available_own={x['id'] for x in items.values() if x.get('source_kind')=='owned'
                               and _available_start(x,min(future_lengths) if future_lengths else length,allowed) is not None}
                reserve=bool(future_lengths and len(available_own)<=len(future_lengths))
                while attempts[0] < 5000:
                    try:
                        item,start=_local_pick(spec,remaining,length,allowed,product,rank_extra,reserve)
                    except ValueError as exc:
                        if index>=deepest[0]: deepest[0]=index;last_error[0]=str(exc)
                        break
                    remaining.pop(item['id'],None);attempts[0]+=1
                    while not moving_source(item,start,length) or same_selected_picture(item,start,length):
                        start+=1.0
                        if start>float(item['end'])-max(MIN_SHOT_SECONDS,length*.75)+.001 or not allowed(item,start,length):break
                    else:
                        this_film.append(source_range(item,start,length));planned.append((item,start))
                        if solve(index+1):return True
                        planned.pop();this_film.pop()
                        continue
                    continue
                return False
            approval = str((variant.get('approval') or {}).get('id') or '')
            from shot_cleanup import POLICY
            replenishment_key = approval + '-' + POLICY.replace('shot-cleanup-', 'material-')
            while True:
                selection_started = monotonic()
                solved = solve(0)
                if not solved and deepest[0] >= 0:
                    index = deepest[0]
                    spec, length = expanded[index]
                    if length >= 2 * MIN_SHOT_SECONDS:
                        # Retain the subtitle interval and use different real footage
                        # for each part when an accepted source is only 1.5 seconds long.
                        first = min(2.0, length-MIN_SHOT_SECONDS)
                        previous = (attempts[0], deepest[0], last_error[0])
                        expanded[index:index+1] = [(spec,first), (spec,length-first)]
                        attempts[0]=0;deepest[0]=-1;last_error[0]='本地已核画面不足'
                        solved = solve(0)
                        if not solved:
                            expanded[index:index+2] = [(spec,length)]
                            attempts[0], deepest[0], last_error[0] = previous
                elapsed_selection += monotonic() - selection_started
                if solved:
                    if on_stage: on_stage('选镜', f'选镜计算累计 {elapsed_selection:.1f} 秒')
                    break
                reason = last_error[0]+('；本地全片组合未找到可用解' if attempts[0]<5000 else '；本地组合达到安全计算上限')
                if (deepest[0] < 0 or not re.fullmatch(r'[A-Za-z0-9_-]{1,90}',approval)
                        or not _replenish_round(db,replenishment_key,expanded[deepest[0]][0],product,reason,
                                                on_stage)):
                    raise ValueError(reason + f'；选镜计算累计 {elapsed_selection:.1f} 秒')
                items=load_items()
                attempts[0]=0;deepest[0]=-1;last_error[0]='本地已核画面不足'
                if on_stage: on_stage('选镜', '已重新读取更新后的素材库')
            this_film.clear()
        for i, (spec, length) in enumerate(expanded):
            future_lengths=[duration for s,duration in expanded[i+1:] if s.get('_own_required')]
            future_own=len(future_lengths)
            available_own={item['id'] for item in items.values() if item.get('source_kind')=='owned'
                           and _available_start(item,min(future_lengths) if future_lengths else length,allowed) is not None}
            reserve_owned=bool(future_own and len(available_own)<=future_own)
            item, start = (planned[i] if planned is not None else
                           _pick(spec,manual_items,used,length,db,allowed) if spec.get('file')
                           else _local_pick(spec,items,length,allowed,product,rank_extra,reserve_owned))
            if planned is None and same_selected_picture(item,start,length):
                raise ValueError('所选镜头与本片已有画面近重复，请换用不同场景')
            if item.get('source_kind') == 'owned':
                spec['label']='本厂原料环节示意' if item.get('_match_context')=='原料环节' else '本厂现场示意'
            elif item.get('_match_context')=='原料环节':spec['label']='原料环节示意'
            if item.get('crop') is not None: spec['crop']=item['crop']
            if on_stage: on_stage('选镜', '已选镜头：' + str(item['file']))
            available = item['end'] - start
            minimum = max(MIN_SHOT_SECONDS,length * .75) if not spec.get('file') else length * .75
            if available + .001 < minimum:
                raise ValueError(f"素材仅 {available:.1f} 秒，镜头需至少 {minimum:.1f} 秒：{item['file']}")
            crop = spec.get('crop')
            fit = spec.get('fit')
            if fit not in (None, 'contain'):
                raise ValueError('镜头 fit 只支持 contain')
            if crop is not None:
                if not isinstance(crop, list) or len(crop) != 4 or any(type(n) is not int for n in crop):
                    raise ValueError('镜头 crop 须为四个整数 [x,y,w,h]')
                x, y, w, h = crop
                info = json.loads(media('ffprobe', ['-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height:stream_side_data=rotation:stream_tags=rotate', '-of', 'json', item['file']]).stdout)
                stream = info['streams'][0]
                rotations = [float(s['rotation']) for s in stream.get('side_data_list', []) if 'rotation' in s]
                if not rotations and 'rotate' in stream.get('tags', {}): rotations = [float(stream['tags']['rotate'])]
                angle = rotations[0] % 360 if rotations else 0
                if min(abs(angle-q) for q in (0,90,180,270,360)) > .01:
                    raise ValueError('视频旋转角度不是直角，无法安全裁切')
                width,height = stream['width'],stream['height']
                if min(abs(angle-90),abs(angle-270)) < .01: width,height = height,width
                if x < 0 or y < 0 or w <= 0 or h <= 0 or x+w > width or y+h > height:
                    raise ValueError('镜头 crop 超出源视频画幅')
            shots.append({'crop': crop, 'fit': fit,'id': item['id'], 'file': item['file'], 'sha': item['sha'], 'start': start, 'length': length, 'source_duration': min(length, available), 'available_duration': available, 'reference': _external_shot(item), 'label':spec.get('label') or ('同类食品工厂实拍参考' if _external_shot(item) else None), 'footage_title':'看营养表每份多少' if _nutrition_packaging(spec) else None, 'cue': spec.get('cue') or spec.get('description') or ''})
            if not spec.get('file'):
                shots[-1].update(cue_indices=spec.get('_cue_indices',[]), own_required=spec.get('_own_required',False),
                                 source_kind=item.get('source_kind'), visual_frames=item.get('visual_frames'), cleanup=item.get('cleanup'),
                                 process_tags=item.get('process_tags') or [])
            used.append(shots[-1])
            this_film.append(source_range(item, start, length))
        focus = variant.get('focus') or variant.get('highlight') or titles[0][:2]
        if not any(focus in line for line in titles):
            raise ValueError('重点词须出现在顶部标题中')
        if max(len(x) for x in titles) > 30:
            raise ValueError('标题单行过长，请压缩到 30 字以内')
        music = None
        music_selection = None
        if kind == 'spoken' and cfg.get('bgm_enabled', True):
            from music_rotation import reserve_music, music_selection_details
            music_key=variant.get('_music_identity') or ('single:' + uuid.uuid4().hex)
            music = reserve_music(db, music_key, topic=''.join(titles), allow_supplement=True)
            music_selection = music_selection_details(db, music_key)
        if on_stage: on_stage('出片')
        from store import sound_effects_enabled
        result = _factory_render(folder, tmp, titles, focus, [] if kind == 'fixed' else lines, cues, shots, kind, music,
                                 approved_narration=approved_narration,music_selection=music_selection,
                                 sound_effects_enabled=sound_effects_enabled(db),check_active=check_active)
        result['source_ranges'] = this_film
        if music is not None:
            result['music_selection'] = music_selection
        return result
