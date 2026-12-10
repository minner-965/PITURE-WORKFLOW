"""On-demand descriptions for downloaded, split footage; never infer a shot from its folder."""
from runtime_paths import path as runtime_path
import json
import os
import sqlite3
import math
from pathlib import Path

from store import DATA, sha
from factory_product_scope import MIN_SHOT_SECONDS
from matching import excluded_factory_media, excluded_factory_shot, EXCLUDED_REFERENCE_IDS

ROOT = Path(os.environ.get('MIXCUT_CONTENT_NETWORK_SHOTS', str(runtime_path('media_library') / '网络素材（抖音）')))
STOP = {'画面','镜头','素材','视频','工厂','车间','生产','设备','现场','产品','展示','操作','进行','一个','一台','可以','以及','香港','万物','物荟','保健','食品','特写','近景','实拍','正在','机器','制作','过程','工作','人员','老板','品牌','成品','包装'}
VISUAL_QUESTION = ('仅依据画面，是否清楚看见车间设备或人员正在做的实际生产、包装、清洁或质检动作？'
                   '描述实际可见的产品形态和具体动作，不根据标题猜测。画面能确认生产动作以“是”开头，'
                   '否则以“否”开头；产品或用途看不出来时仍请照实判断动作。'
                   '只描述现场，不把叠字当证据；可见配液罐、液体灌装或棕色小玻璃瓶灌装时照实说明。')
WAREHOUSE_QUESTION = ('画面是否能看见仓库或物流的具体动作？能确认时以是开头，否则以否开头。'
                      '只描述直接看到的动作与物体，不推测货物品类和场所资质，不读取画中文字。')


def terms(value):
    import re
    value = str(value).lower()
    for word in ('包装盒', '盒盖', '开盒'):
        value = value.replace(word, word + ' 纸盒 ')
    for word in STOP:
        value = value.replace(word, ' ')
    chunks = re.findall(r'[\w\u4e00-\u9fff]+', value)
    return {chunk[i:i+2] for chunk in chunks for i in range(len(chunk)-1) if not chunk[i:i+2].isdigit()}


def discover(db, query, model_factory=None, limit_dirs=None, limit_shots=None, analyze=True):
    """Return described shot files, a short failure note; cached by content hash."""
    requested = terms(query)
    if not requested or not ROOT.is_dir():
        return [], '没有可检索的网络镜头目录或具体画面关键词'
    from factory_product_scope import eligible
    index = DATA / '食品生产素材内容核查.json'
    try:
        approved = {str(x.get('sha256','')).lower() for x in json.loads(index.read_text('utf-8-sig')).get('items', []) if eligible(x)}
    except (OSError, ValueError, TypeError):
        return [], '缺少已核实食品生产素材索引，请先逐镜审核或补充素材'
    candidates = []
    for metadata in ROOT.rglob('来源.json'):
        try:
            data = json.loads(metadata.read_text('utf-8-sig'))
            if not isinstance(data, dict):
                continue
            if (excluded_factory_media(metadata, source_title=str(data.get('标题', ''))) or str(data.get('对标库ID', '')) in EXCLUDED_REFERENCE_IDS
                    or str(data.get('作品ID', '')) in EXCLUDED_REFERENCE_IDS):
                continue
            if not isinstance(data, dict) or not isinstance(data.get('镜头'), list):
                continue
            refshots = []
            try:
                row = db.execute('SELECT data FROM refs WHERE id=?', (data.get('对标库ID'),)).fetchone()
                if row:
                    refshots = json.loads(row[0]).get('shots', [])
                    if not isinstance(refshots, list):
                        refshots = []
            except (ValueError, KeyError, sqlite3.Error):
                pass
            evidence = ' '.join(str(s.get('visual') or s.get('description') or s.get('描述') or '')
                                for s in data.get('镜头', []) + refshots if isinstance(s, dict))
            overlap = len(requested & terms(str(metadata.parent.parent.name) + ' ' + str(data.get('标题', '')) + ' ' + evidence))
            if overlap:
                candidates.append((overlap, str(metadata), data, refshots))
        except (OSError, ValueError, TypeError, AttributeError):
            continue
    candidates.sort(key=lambda x: (-x[0], x[1]))
    result, pending = [], []
    DATA.mkdir(parents=True, exist_ok=True)
    cache = sqlite3.connect(DATA / 'network-shot-captions.sqlite3', timeout=30)
    cache.execute('CREATE TABLE IF NOT EXISTS captions(sha TEXT PRIMARY KEY, text TEXT NOT NULL)')
    cache.commit()
    for _, name, data, refshots in (candidates[:limit_dirs] if limit_dirs is not None else candidates):
        folder = Path(name).parent.resolve()
        for shot in data.get('镜头', []):
            try:
                if not isinstance(shot, dict):
                    continue
                path = (folder / str(shot.get('file', ''))).resolve()
                start, end = float(shot.get('start', 0)), float(shot.get('end', 0))
                if excluded_factory_shot(data.get('作品ID'), start, end):
                    continue
                if not path.is_relative_to(folder) or not path.is_file() or not math.isfinite(start) or not math.isfinite(end) or start < 0 or end-start < .5:
                    continue
                digest = sha(path)
                if digest.lower() not in approved or excluded_factory_media(path, digest):
                    continue
            except (OSError, ValueError, TypeError):
                continue
            visual = str(shot.get('visual') or shot.get('description') or shot.get('描述') or '')
            midpoint = (start + end) / 2
            if not visual:
                for s in refshots:
                    try:
                        if isinstance(s, dict) and float(s.get('start', 0)) <= midpoint < float(s.get('end', 0)) and s.get('visual'):
                            visual = str(s['visual'])
                            break
                    except (ValueError, TypeError):
                        continue
            row = cache.execute('SELECT text FROM captions WHERE sha=?', (digest,)).fetchone()
            visual = visual or (row[0] if row else '')
            entry = {'id': digest + '@0.000-' + f'{end-start:.3f}', 'file': str(path), 'sha': digest,
                     'start': 0., 'end': end-start, 'groups': [], 'types': [], 'text': visual, 'origin':'external'}
            if visual:
                result.append(entry)
            elif limit_shots is None or len(pending) < limit_shots:
                pending.append((entry, midpoint, data.get('原片'), path, (end-start)/2))
    if pending and analyze:
        if model_factory is None:
            from model import Model
            model_factory = Model
        model = model_factory()
        try:
            # One split file at a time avoids depending on the original still being present.
            for entry, _, _, path, frame in pending:
                captions = model.caption_shots({'path': str(path)}, [{'frame_time': frame}])
                if captions and captions[0].strip():
                    entry['text'] = captions[0].strip()
                    with cache:
                        cache.execute('INSERT OR REPLACE INTO captions VALUES (?,?)', (entry['sha'], entry['text']))
                    result.append(entry)
        except TimeoutError:
            cache.close()
            raise
        except (OSError, ValueError, RuntimeError) as exc:
            cache.close()
            return result, '网络镜头视觉分析失败：' + str(exc)
        finally:
            model.close()
    cache.close()
    return result, ('候选镜头缺少可用画面描述' if not result else '')


FRAME_STEP = .5      # seconds between sampled frames across the whole shot
FRAME_MAX = 12
FRAME_SCALE = 768


def frame_times(start, end):
    """Dense frames from 5% to 95% of the shot: one every half second, 3 to 12 frames."""
    start, end = float(start), float(end)
    a, b = start + (end - start) * .05, start + (end - start) * .95
    count = max(3, min(FRAME_MAX, int((b - a) / FRAME_STEP) + 1))
    return [round(a + (b - a) * k / (count - 1), 3) for k in range(count)]


def evidence_frames(production, count):
    production = sorted(production)
    if len(production) >= 3:
        return [production[0], production[len(production) // 2], production[-1]]
    keep = list(production)
    for i in range(count):
        if len(keep) == 3: break
        if i not in keep: keep.append(i)
    return sorted(keep)


def _caption_parallel(model, request, times):
    """Ask frame by frame on the shared server's parallel slots."""
    from concurrent.futures import ThreadPoolExecutor
    def one(t):
        # One unreadable frame (e.g. a time just past the clip end) or a dropped connection
        # costs that frame only; it is retried once, then left out.
        for attempt in range(2):
            try:
                answer = model.caption_shots(request, [{'frame_time': t if not attempt else max(0., t - .1)}])
                return answer[0] if answer else ''
            except ValueError as exc:
                if attempt:
                    from model import progress
                    progress(f'跳过读不出的一帧（{t:.2f} 秒）：' + str(exc)[:160])
                    return ''
    with ThreadPoolExecutor(max_workers=min(4, len(times))) as pool:
        return list(pool.map(one, times))


def verify_visual(query, items, length, model_factory=None, limit=None, *, shared_model=None, diagnostics=None):
    """Require object, action and food-production evidence in three frames."""
    requested = terms(query)
    # The source's existing shot description must provide some visual overlap
    # before expensive three-frame inspection. A zero-overlap inventory entry
    # cannot establish the requested object or action.
    viable = [x for x in items if x['end'] - x['start'] >= MIN_SHOT_SECONDS]
    viable.sort(key=lambda x: (len(requested & terms(x['text'])), len(x['text'])), reverse=True)
    if not viable:
        return []
    if model_factory is None:
        from model import Model
        model_factory = Model
    model = shared_model
    DATA.mkdir(parents=True, exist_ok=True)
    cache = sqlite3.connect(DATA / 'network-shot-captions.sqlite3', timeout=30)
    cache.execute('CREATE TABLE IF NOT EXISTS confirmations(sha TEXT, question TEXT, answer TEXT, PRIMARY KEY(sha,question))')
    try:
        for item in (viable[:limit] if limit is not None else viable):
            from factory_product_scope import classify_frames, _owned_kind, FRAME_QUESTION
            warehouse = _owned_kind(item.get('factory_context')) == '保税仓'
            question = WAREHOUSE_QUESTION if warehouse else FRAME_QUESTION
            times = (frame_times(item['start'], item['end']) if not warehouse else
                     [item['start'] + (item['end'] - item['start']) * x for x in (.15, .5, .85)])
            question_key = question + '\n时间范围:' + repr((float(item['start']),float(item['end'])))
            row = cache.execute('SELECT answer FROM confirmations WHERE sha=? AND question=?', (item['sha'], question_key)).fetchone()
            parts = row[0].splitlines() if row else []
            if len(parts) != len(times) or not all(part.strip() for part in parts):
                if model is None:
                    model = model_factory()
                request = {'path': item['file'], 'question': question,
                           **({} if warehouse else {'scale': FRAME_SCALE, 'max_tokens': 160})}
                responses = _caption_parallel(model, request, times)
                pairs = [(t, ' '.join(str(r).split())) for t, r in zip(times, responses)]
                if not warehouse and sum(1 for _, a in pairs if a) >= 3:
                    pairs = [(t, a) for t, a in pairs if a]  # judge on the frames that were read
                times = [t for t, _ in pairs]; parts = [a for _, a in pairs]
                if len(parts) == len(times) and all(parts):
                    with cache:
                        cache.execute('INSERT OR REPLACE INTO confirmations VALUES(?,?,?)', (item['sha'], question_key, '\n'.join(parts)))
            if len(parts) == len(times) and all(parts):
                scope = classify_frames(parts, factory_context=item.get('factory_context'))
                if diagnostics is not None:
                    diagnostics.append({'answers':parts, 'scope':scope})
                if not scope['eligible']: continue
                # Library proof keeps three frames (film QC and cleanup checks read three):
                # the first, middle and last usable frames, padded with neighbours if only two.
                keep = evidence_frames(scope.get('production_frames') or [], len(times))
                proof_scope = classify_frames([parts[i] for i in keep], factory_context=item.get('factory_context'))
                if not proof_scope['eligible']: continue
                return [{**item, 'dosage_tags': scope['dosage_tags'], 'stage_tags': scope['stage_tags'], 'process_tags': scope.get('process_tags', []),
                         'visual_evidence': {'question': question, 'frames': [times[i] for i in keep], 'answers': [parts[i] for i in keep],
                                             'scope': proof_scope, 'frame_scopes': proof_scope['frames'],
                                             'all_frames': times, 'all_answers': parts}}]
    finally:
        if shared_model is None and model is not None:
            model.close()
        cache.close()
    return []


class ShotReviewError(ValueError):
    def __init__(self, reason, detail=''):
        self.reason = reason
        self.detail = detail
        super().__init__(reason + ('：' + detail if detail else ''))


def vet_production_shot(item, output_dir, *, query='', model_factory=None,
                        shared_model=None, cleanup_fn=None):
    """Apply the same scope gate before and after text cleanup at each intake."""
    from pathlib import Path
    from factory_product_scope import TEXT_CLEANUP_FAILED
    from shot_cleanup import clean_shot, probe
    from source_caption_guard import verify_auto_cleanup
    from store import sha

    def assess(candidate):
        diagnostics = []
        observed = verify_visual(query, [candidate], candidate['end'] - candidate['start'],
                                 model_factory=model_factory, shared_model=shared_model,
                                 diagnostics=diagnostics)
        if not observed:
            reason = diagnostics[-1]['scope']['reason'] if diagnostics else '三帧观察不完整'
            raise ShotReviewError(reason)
        return observed[0]

    before = assess(item)['visual_evidence']
    if shared_model is not None:
        shared_model.close()

    try:
        original_size = {'original_size':item['original_size']} if item.get('original_size') else {}
        clean = (cleanup_fn or clean_shot)(item['file'], source_sha=item['sha'], output_dir=output_dir,
                                         **original_size)
    except ValueError as exc:
        raise ShotReviewError(TEXT_CLEANUP_FAILED, str(exc)) from exc

    file = Path(clean['file']).resolve()
    digest = sha(file)
    proof = clean['evidence']
    if digest != clean['sha256'] or proof.get('source_sha256') != item['sha']:
        raise ValueError('清理证据与文件指纹不符')
    if not file.is_relative_to(Path(output_dir).resolve()):
        raise ValueError('清理结果不在指定目录')
    verify_auto_cleanup(file, proof)
    duration = probe(file)['duration']
    cleaned = {**item, 'file':str(file), 'sha':digest, 'id':digest+'@0', 'start':0., 'end':duration}
    return assess(cleaned), proof, before
