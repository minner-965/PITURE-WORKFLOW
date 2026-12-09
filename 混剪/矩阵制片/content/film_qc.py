"""Fail-closed post-render audit, independent of the publishing queue.

This module intentionally reports unimplemented image/audio checks as
unverified instead of trusting a renderer's own metadata.
"""
from runtime_paths import path as runtime_path
import difflib
import hashlib
import json
import math
import re
import subprocess
import tempfile
from pathlib import Path
from store import BIN, DATA
from voice_timeline import sense_timestamps, pcm
from voice_qc import characters, syllables, speech_difference, compare_speech
from caption_display import display_caption, display_captions, format_srt

FFMPEG=runtime_path('ffmpeg'); FFPROBE=runtime_path('ffprobe')
PYTHON=Path(str(runtime_path('workspace') / 'WechatVideo/_kit/runtime/python/python.exe'))
WORKER=Path(__file__).with_name('film_qc_worker.py')
MIX_BALANCE_QC_VERSION='final-stems-aac-effects-fitted-v3'
SUBTITLE_QC_VERSION='clean-caption-card-and-frame-context-v3'
CAPTION_POLICY_SHA256=hashlib.sha256(Path(__file__).with_name('caption_display.py').read_bytes()).hexdigest()

def caption_compact(text):
    return ''.join(display_caption(text).split())

def caption_has_punctuation(text):
    return ''.join(str(text or '').split())!=caption_compact(text)

def validate_caption_timeline(script, subtitles, cards):
    if not isinstance(subtitles,list) or not subtitles:raise ValueError('缺少字幕时序')
    if caption_compact(''.join(x.get('text','') for x in subtitles))!=caption_compact(script):raise ValueError('字幕文字、数字或有意义符号与审批稿不一致')
    visible=[x for x in cards if str(x.get('text') or '').strip()]
    if len(visible)!=len(subtitles):raise ValueError('现场卡片与字幕屏数量不一致')
    subtitle_raw=[str(x.get('text') or '') for x in subtitles];card_raw=[str(x.get('text') or '') for x in visible]
    subtitle_display=display_captions(subtitle_raw);card_display=display_captions(card_raw)
    if any(''.join(raw.split())!=''.join(clean.split()) for raw,clean in zip(subtitle_raw,subtitle_display)):raise ValueError('字幕时序含可去标点')
    previous_end=0
    for i,(sub,card) in enumerate(zip(subtitles,visible)):
        if (''.join(card_raw[i].split())!=''.join(card_display[i].split()) or
            ''.join(subtitle_display[i].split())!=''.join(card_display[i].split())):
            raise ValueError(f'第 {i+1} 屏卡片文字或标点不一致')
        first=max(previous_end,round(float(sub['start'])*25)) if 'start' in sub else int(sub['first'])
        last=(math.ceil(float(sub['end'])*25) if i==len(subtitles)-1 else round(float(sub['end'])*25)) if 'end' in sub else int(sub['last'])
        if last<=first or first!=int(card['first']) or last!=int(card['last']):
            raise ValueError(f'第 {i+1} 屏卡片时间不一致')
        previous_end=last
    return visible

def _caption_size(layout, cue, branding):
    """Use the same title exit frame as the factory's rendered caption card."""
    during_title = int(cue['first']) < int(branding['title_end_frame'])
    return layout['intro_caption_px' if during_title else 'body_caption_px']

def validate_caption_srt(subtitle_file,video,cards,expected_sha=None):
    sidecar=Path(subtitle_file).resolve()
    if sidecar!=Path(video).with_suffix('.srt').resolve() or not sidecar.is_file():raise ValueError('SRT 不在对应成片旁或文件缺失')
    digest=_sha(sidecar)
    if expected_sha and expected_sha!=digest:raise ValueError('SRT 指纹不符')
    if sidecar.read_text(encoding='utf-8-sig').replace('\r\n','\n')!=format_srt(cards).replace('\r\n','\n'):
        raise ValueError('SRT 文字、空格或量化时间与实际卡片不一致')
    return digest

def verify_caption_streams(path,proof):
    """Compare every final caption-band frame to the originating encoded cut."""
    def frame_hashes(source):
        proc=_run([FFMPEG,'-nostdin','-v','error','-i',source,'-map','0:v:0','-an',
                   '-vf','crop=1080:800:0:900','-fps_mode','passthrough','-f','framemd5','-'],600)
        if proc.returncode:raise ValueError('无法流式核对字幕画面')
        rows=[]
        for line in proc.stdout.decode('ascii').splitlines():
            if not line.startswith('#') and line.strip():rows.append(line.rsplit(',',1)[-1].strip())
        return rows
    actual=frame_hashes(path);expected=[];stage=Path(proof['stage']).resolve();cuts=[]
    for i,shot in enumerate(proof['shots']):
        if int(shot['first'])!=len(expected):raise ValueError('镜头帧区间不连续')
        cut=stage/'cuts'/f'cut{int(shot["id"]):02}.mp4'
        if not cut.is_file():raise ValueError(f'第 {i+1} 镜缺少编码原切片')
        values=frame_hashes(cut)
        if len(values)!=int(shot['last'])-int(shot['first']):raise ValueError(f'第 {i+1} 镜编码切片帧数不符')
        expected.extend(values);cuts.append({'shot_index':i,'file':str(cut),'sha256':_sha(cut),'frames':len(values)})
    if len(actual)!=len(expected):raise ValueError('成片与编码切片帧数不符')
    mismatch=[i for i,(a,b) in enumerate(zip(actual,expected)) if a!=b]
    return {'frames':len(actual),'mismatch_count':len(mismatch),'first_mismatches':mismatch[:10],
            'band':[0,900,1080,800],'method':'逐帧字幕区域解码哈希对比现场编码切片','cuts':cuts,'passed':not mismatch}

def worker(job):
    proc=subprocess.run([str(PYTHON),'-X','utf8',str(WORKER)],input=json.dumps(job,ensure_ascii=False),encoding='utf-8',capture_output=True,timeout=180,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if proc.returncode: raise ValueError(proc.stderr[-600:])
    return json.loads(proc.stdout)

def _run(args,timeout=240):
    return subprocess.run([str(x) for x in args],capture_output=True,timeout=timeout,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))

def _sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for data in iter(lambda:f.read(1024*1024),b''):h.update(data)
    return h.hexdigest()

def mix_evidence_valid(m):
    try:
        fields=('mix_output_correlation','mix_output_residual_db','stem_sum_residual_db',
                'narration_voice_residual_db','mix_output_gain','voice_component_gain',
                'music_component_gain','component_residual_db','speaking_gap_db','music_source_correlation_median')
        if not all(math.isfinite(float(m[k])) for k in fields):return False
        return (m['mix_output_correlation']>=.98 and m['mix_output_residual_db']<=-20 and
                m['stem_sum_residual_db']<=-40 and m['narration_voice_residual_db']<=-15 and
                .7<=m['mix_output_gain']<=1.3 and .7<=m['voice_component_gain']<=1.3 and
                .7<=m['music_component_gain']<=1.3 and m['component_residual_db']<=-20 and
                m['music_source_correlation_median']>=.8)
    except (KeyError,TypeError,ValueError):return False

def mix_gap_valid(gap,target,tolerance):
    try:
        gap,target,tolerance=map(float,(gap,target,tolerance))
        return all(math.isfinite(v) for v in (gap,target,tolerance)) and tolerance>=0 and target-tolerance<=gap<=target+tolerance
    except (TypeError,ValueError):return False

def _video_packets(path):
    proc=_run([FFPROBE,'-v','error','-select_streams','v:0','-show_entries','packet=pts,dts,duration,size','-of','csv=p=0',path],300)
    if proc.returncode or not proc.stdout:raise ValueError('无法读取视频时间戳')
    return hashlib.sha256(proc.stdout).hexdigest()

def confirm_sentence(data,text,result):
    got=characters(''.join(result.get('tokens',[]))) if result else ''
    comparison=compare_speech(data,text,result) if result else None
    return {'expected':characters(text),'recognized':got,'pcm_sha256':hashlib.sha256(data).hexdigest(),
            'independent_asr':comparison.get('independent_asr') if comparison else None,
            'passed':bool(comparison) and not comparison['structural_errors'] and not comparison['corroborated']}

def _small_ocr_difference(expected,actual):
    if not expected or not actual:return False
    edits=difflib.SequenceMatcher(a=expected,b=actual,autojunk=False).get_opcodes()
    return sum(max(i2-i1,j2-j1) for op,i1,i2,j1,j2 in edits if op!='equal')<=2

def _inside(box,region,margin=8):
    x,y,w,h=box; a,b,c,d=region
    return x>=a-margin and y>=b-margin and x+w<=c+margin and y+h<=d+margin

def _ocr_center(box,width,height,angle):
    x,y,w,h=box;cx=x+w/2;cy=y+h/2
    if angle is None:return cx,cy
    angle=float(angle)
    if not math.isfinite(angle) or abs(angle)>30:raise ValueError('OCR 文字角度异常')
    rad=math.radians(angle);dx=cx-width/2;dy=cy-height/2
    return width/2+math.cos(rad)*dx-math.sin(rad)*dy,height/2+math.sin(rad)*dx+math.cos(rad)*dy

def _visible_source_box(shot,width,height):
    """Reproduce the factory's fill crop only when its geometry is unambiguous."""
    try:
        if shot.get('footageFrame'):
            left,top,w,h=map(int,shot['area']);return [left,top,left+w,top+h]
        if shot.get('mode') not in ('fill','crop_fit'):return None
        left,top,w,h=map(int,shot['area']);fx=float(shot['fx']);fy=float(shot['fy']);zoom=float(shot['zoom'])
        if left<0 or top<0 or w<=0 or h<=0 or left+w>width or top+h>height or not all(math.isfinite(x) for x in (fx,fy,zoom)) or zoom<=0:return None
        if shot['mode']=='crop_fit':
            # Factory graph crops before splitting into the blurred background and foreground.
            return [left,top,left+w,top+h]
        even=lambda n:2*int(n//2)
        cw=max(4,even(min(w,h*9/16)/zoom));ch=max(4,even(cw/(9/16)))
        ch=min(ch,h);cw=min(cw,w)
        x=even(max(0,min(w-cw,fx*w-cw/2)));y=even(max(0,min(h-ch,fy*h-ch/2)))
        return [left+x,top+y,left+x+cw,top+y+ch]
    except (KeyError,TypeError,ValueError,OverflowError):return None

def _intersects_visible(box,region):
    if not region:return True
    x,y,w,h=box;a,b,c,d=region
    return x<c and x+w>a and y<d and y+h>b

def _fill_projection(shot,width,height):
    """Reproduce cut.py's fill background, including FFmpeg crop clamping."""
    if shot.get('footageFrame'):
        left,top,w,h=map(int,shot['area']);x,y,cw,ch=map(int,shot['footageFrame']['contentRect'])
        return {'source_rect':[left,top,w,h],'output_rect':[x,y,cw,ch],
                'filter':f'crop={w}:{h}:{left}:{top},scale={cw}:{ch}:flags=lanczos,pad=1080:1920:{x}:{y}:color=black,setsar=1,format=yuv420p'}
    if shot.get('mode')!='fill':return None
    left,top,w,h=map(int,shot['area']);fx=float(shot['fx']);fy=float(shot['fy']);zoom=float(shot['zoom'])
    if min(w,h,width,height)<=0 or zoom<=0 or not all(math.isfinite(v) for v in (fx,fy,zoom)):return None
    even=lambda n:2*int(n//2)
    cw=max(4,even(min(w,h*9/16)/zoom));ch=max(4,even(cw/(9/16)))
    ch=min(ch,h);cw=min(cw,w)
    x=left+even(max(0,min(w-cw,fx*w-cw/2)));y=top+even(max(0,min(h-ch,fy*h-ch/2)))
    if cw>width or ch>height:return None
    # FFmpeg crop constrains requested x/y to the decoded, autorotated frame.
    actual_x=even(max(0,min(width-cw,x)));actual_y=even(max(0,min(height-ch,y)))
    tone=''
    if shot.get('transfer') in ('arib-std-b67','smpte2084'):
        tone='zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=mobius:desat=1.5,zscale=t=bt709:m=bt709:r=limited,'
        if 'hlg_highlight_peak' in shot:
            peak=float(shot['hlg_highlight_peak'])
            if not math.isfinite(peak) or peak<=0:return None
            tone=f'zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:peak={peak:g}:desat=1.5,zscale=t=bt709:m=bt709:r=limited,format=yuv420p,'
    vf=f'crop={cw}:{ch}:{x}:{y},'+tone+'scale=1080:1920:flags=bicubic,setsar=1,format=yuv420p'
    return {'source_rect':[actual_x,actual_y,cw,ch],'filter':vf}

def _glyphs_pass(check,precision,recall,glyph_precision,glyph_recall):
    glyphs=check.get('glyphs') or []
    return (bool(glyphs) and check['precision']>=precision and check['recall']>=recall and
            all(x['precision']>=glyph_precision and x['recall']>=glyph_recall for x in glyphs))

def _reviewed_owned_cut(path,digest,library):
    """Check the existing reviewed-cut ledger and the actual owned parent."""
    import sqlite3
    ledger=path.parent/'来源记录.json'
    if not ledger.is_file():return None
    rows=json.loads(ledger.read_text(encoding='utf-8-sig'))
    dbfile=DATA/'content.sqlite3'
    with sqlite3.connect(dbfile.resolve().as_uri()+'?mode=ro',uri=True) as db:
        registered=db.execute('SELECT path,hint FROM owned WHERE sha=?',(digest,)).fetchall()
    if not any(Path(p).resolve()==path and '自有工厂' in str(hint) for p,hint in registered):return None
    for row in rows:
        try:
            parent=Path(row['source']).resolve(); span=row['reviewed_span_seconds']
            if (Path(row['file']).resolve()!=path or row['sha256'].lower()!=digest or
                not re.fullmatch(r'[0-9a-f]{64}',row['source_sha256'].lower()) or not parent.is_relative_to(library) or
                len(span)!=2 or float(span[0])<0 or float(span[1])<=float(span[0])):continue
            if parent.is_file() and _sha(parent)!=row['source_sha256'].lower():continue
            if parent.is_file():
                original_probe=_run([FFPROBE,'-v','error','-show_entries','format=duration','-of','json',parent])
                if original_probe.returncode or float(span[1])>float(json.loads(original_probe.stdout)['format']['duration'])+.15:continue
            proc=_run([FFPROBE,'-v','error','-show_entries','format=duration','-of','json',path])
            duration=float(json.loads(proc.stdout)['format']['duration'])
            if proc.returncode or abs(duration-(float(span[1])-float(span[0])))>.15:continue
            return {'parent':str(parent),'parent_sha256':row['source_sha256'].lower(),'parent_available':parent.is_file(),
                    'reviewed_span_seconds':span,'owned_index_path':str(dbfile),'review_ledger':str(ledger),'review_ledger_sha256':_sha(ledger)}
        except (KeyError,ValueError,TypeError,OSError):continue
    return None

def _reviewed_physical_region(path,digest,second,box,width,height,*,hash_file=_sha):
    """Only an exact source, reviewed time, dimensions and region qualify."""
    try:
        from source_caption_guard import RULES
        rules=json.loads(Path(RULES).read_text(encoding='utf-8-sig'))
        entries=[x for x in rules.get('physical_text_reviews',[]) if x.get('source_sha256')==digest]
        if len(entries)!=1:return None
        document=(DATA/entries[0]['review_path']).resolve()
        if not document.is_relative_to(DATA.resolve()) or not document.is_file() or hash_file(document)!=entries[0]['review_sha256']:return None
        proof=json.loads(document.read_text(encoding='utf-8-sig')); evidence=Path(proof['evidence_file'])
        if (proof['version']!=1 or proof['source_sha256']!=digest or Path(proof['source_file']).resolve()!=Path(path).resolve() or
            proof['source_dimensions']!=[width,height] or not evidence.is_file() or hash_file(evidence)!=proof['evidence_sha256']):return None
        if proof.get('supplement_file'):
            supplement=Path(proof['supplement_file'])
            if not supplement.is_file() or hash_file(supplement)!=proof.get('supplement_sha256'):return None
        for item in proof.get('evidence_files',[]):
            artifact=Path(item['file'])
            if not artifact.is_file() or hash_file(artifact)!=item['sha256']:return None
        for region in proof['regions']:
            x,y,w,h=region['box']
            if float(region['start'])<=second<=float(region['end']) and _inside(box,[x,y,x+w,y+h],2):
                return {'evidence':str(document),'evidence_sha256':hash_file(document),'region':region['name']}
    except (OSError,KeyError,ValueError,TypeError):pass
    return None

def _reviewed_external_window(file, digest, shot, rendered, start, end):
    """Recheck a library-reviewed external window against its independent source evidence."""
    import sqlite3
    from contextlib import closing
    from source_caption_guard import apply_reviewed_crop
    from visual_index import INDEX

    if Path(rendered['source']).resolve() != file or rendered['key'] != digest:
        raise ValueError('已审裁切没有直接绑定原始画面')
    with closing(sqlite3.connect(INDEX.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        windows = db.execute("""SELECT start,end,frames_json FROM observations
            WHERE sha=? AND path=? AND source_kind='external' AND status='observed'
            AND start<=? AND end>=?""", (digest, str(file), start + .001, end - .001)).fetchall()
    matched = [(a, b, json.loads(raw)) for a, b, raw in windows
               if f'{digest}@{a:.3f}-{b:.3f}' == shot['id']]
    if len(matched) != 1:
        raise ValueError('未找到唯一的已核下载素材时段')
    a, b, frames = matched[0]
    if len(frames) != 3 or frames != shot.get('visual_frames'):
        raise ValueError('下载时段三帧与独立入库记录不一致')
    times = [float(frame['seconds']) for frame in frames]
    if not (a <= times[0] < times[1] < times[2] <= b):
        raise ValueError('下载素材三帧时刻无效')
    for frame in frames:
        if not frame.get('text') or not frame.get('question'):
            raise ValueError('三帧记录缺实际画面描述')
        check = _run([FFMPEG,'-nostdin','-v','error','-ss',str(frame['seconds']),'-i',file,
                      '-frames:v','1','-vf','scale=384:384:force_original_aspect_ratio=decrease',
                      '-f','image2pipe','-c:v','mjpeg','-'])
        if check.returncode or not check.stdout or hashlib.sha256(check.stdout).hexdigest() != frame['frame_sha256']:
            raise ValueError('已审三帧与原始影片像素指纹不一致')
    stream = json.loads(_run([FFPROBE,'-v','error','-select_streams','v:0','-show_entries',
        'stream=width,height:stream_side_data=rotation:stream_tags=rotate','-of','json',file]).stdout)['streams'][0]
    w, h = stream['width'], stream['height']
    rotation = next((x['rotation'] for x in stream.get('side_data_list', []) if 'rotation' in x),
                    stream.get('tags', {}).get('rotate', 0))
    if abs(float(rotation)) % 180 == 90:
        w, h = h, w
    crop, rule = apply_reviewed_crop(digest, w, h, shot.get('crop'), start, end)
    if (not rule or rule != shot['cleanup'].get('record') or
            crop != shot.get('crop') or rendered['area'] != (crop or [0, 0, w, h])):
        raise ValueError('成片所用裁切与当前源画面核查记录不一致')
    return {'observation_id':shot['id'], 'library_seconds':[a,b], 'sample_seconds':times,
            'frame_sha256':[f['frame_sha256'] for f in frames], 'crop':crop,
            'crop_review_sha256':rule.get('crop_review_evidence_sha256'),
            'review_rule_sha256':hashlib.sha256(json.dumps(rule,sort_keys=True,ensure_ascii=False).encode()).hexdigest()}


def _reviewed_local_reference(path,digest,start,end,index,result,film_sha):
    """Use an explicitly approved shot binding in the user's allowed folders."""
    try:
        evidence=Path(result['source_evidence_file']).resolve();doc=json.loads(evidence.read_text(encoding='utf-8-sig'))
        review=doc['user_review'];shots=doc['shots'];shot=shots[index]
        if (review.get('status')!='已通过' or review.get('film_sha256')!=film_sha or doc.get('sha256')!=film_sha or
            Path(doc.get('file') or '').resolve()!=Path(result['file']).resolve() or
            Path(shot['file']).resolve()!=path or shot['sha'].lower()!=digest or
            abs(float(shot['start'])-start)>.15 or abs(float(shot['source_duration'])-(end-start))>.15):return None
        root=Path(str(runtime_path('media_library'))).resolve()
        products=(root/'产品图').resolve();certs=(root/'三个证书'/'T3脱敏样张').resolve()
        ports=(root/'海运港口（剪辑').resolve();cooperation=(root/'合作画面（剪辑').resolve()
        if path.is_relative_to(products):kind='已批准产品图示'
        elif path.is_relative_to(certs):
            record=json.loads((certs/'来源记录.json').read_text(encoding='utf-8-sig'))
            parent=Path(record['source']).resolve()
            if record['output_sha256'].lower()!=digest or Path(record['output']).name!=path.name or not parent.is_file() or _sha(parent)!=record['source_sha256'].lower():return None
            kind='已批准脱敏样张示意'
        elif path.is_relative_to(ports) or path.is_relative_to(cooperation):
            if not shot.get('label'):return None
            records=products/'T3工厂口播图示';matched=False
            for side in records.glob('*来源.json'):
                try:
                    source=json.loads(side.read_text(encoding='utf-8-sig'))
                    if (Path(source.get('source') or '').resolve()==path and source.get('source_sha256','').lower()==digest and
                        float(source['source_start_seconds'])<=start+.15 and end<=float(source['source_end_seconds'])+.15):matched=True;break
                except (OSError,ValueError,KeyError,TypeError):continue
            if not matched:return None
            kind='已批准来源时段的情景示意'
        else:return None
        return {'kind':kind,'approval_evidence':str(evidence),'approval_evidence_sha256':_sha(evidence),'shot_index':index,'label':shot.get('label')}
    except (OSError,ValueError,KeyError,TypeError,IndexError):return None

def check_film(result, *, script_text, title_lines, bgm_enabled=True):
    metrics={'limitations':['成片画面 OCR 当前为 12 个时间点；源镜头 OCR 每半秒、视觉每镜三帧，仍可能漏短时文字或隐蔽水印','音轨句级识别和图像识别均为自动结果，存在误差']} ; findings=[]
    evidence_hashes = {}
    def evidence_hash(path):
        # One film can reference the same proof images in hundreds of OCR boxes.
        info = path.stat()
        key = (path, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
        if key not in evidence_hashes:
            evidence_hashes[key] = _sha(path)
        return evidence_hashes[key]
    def fail(check,reason,repair='rerender',shot_index=None,line_index=None,screen_index=None):
        findings.append({'check':check,'reason':reason,'repair':repair,'shot_index':shot_index,'line_index':line_index,'screen_index':screen_index})
    path=Path(result.get('file',''))
    if not path.is_file():
        fail('file','成片不存在');return {'passed':False,'sha256':metrics.get('sha256'),'findings':findings,'metrics':metrics}
    digest=_sha(path);metrics['sha256']=digest
    if result.get('sha256') and digest!=result['sha256']:fail('file','成片指纹不符')
    try:
        proc=_run([FFPROBE,'-v','error','-show_streams','-show_format','-of','json',path]);p=json.loads(proc.stdout)
        if proc.returncode:raise ValueError(proc.stderr.decode('utf-8','replace')[-300:])
        videos=[x for x in p['streams'] if x['codec_type']=='video'];audio=[x for x in p['streams'] if x['codec_type']=='audio']
        duration=float(p['format']['duration']);metrics['duration_seconds']=duration
        if len(videos)!=1 or (videos[0].get('width'),videos[0].get('height'))!=(1080,1920):fail('resolution','视频不是 1080×1920')
        if len(audio)!=1:fail('audio_stream','成片需要一条音轨')
        if not math.isfinite(duration) or duration<=0:fail('duration','视频时长无效')
        if result.get('seconds') and abs(duration-float(result['seconds']))>.12:fail('duration','视频与配音时序时长不一致')
    except Exception as e:
        fail('probe','无法检查成片媒体信息：'+str(e));return {'passed':False,'sha256':metrics.get('sha256'),'findings':findings,'metrics':metrics}
    if result.get('video_evidence_file'):
        try:
            from shot_cleanup import video_signature
            evidence=Path(result['video_evidence_file']).resolve();doc=json.loads(evidence.read_text(encoding='utf-8-sig'))
            old=Path(result['source_film']).resolve();manifest=json.loads(Path(result['factory_manifest']).read_text(encoding='utf-8-sig'))
            candidate=Path(manifest['stage']).resolve()/'candidate.mp4'
            if doc.get('sha256')!=digest or Path(doc.get('file') or '').resolve()!=path.resolve() or _sha(old)!=doc['source_film_sha256']:
                raise ValueError('修订片或上一版指纹不符')
            streams=[video_signature(x) for x in (path,old,candidate)];packets=[_video_packets(x) for x in (path,old,candidate)]
            if len(set(streams))!=1 or len(set(packets))!=1:raise ValueError('修订片、前版与工程画面码流或时间戳不一致')
            metrics['video_inheritance']={'evidence':str(evidence),'evidence_sha256':_sha(evidence),'source_film':str(old),'source_sha256':_sha(old),
                                          'factory_candidate':str(candidate),'video_sha256':streams[0],'packets_sha256':packets[0]}
        except Exception as e:fail('shot_content','修订画面继承核验失败：'+str(e),'manual')
    proc=_run([FFMPEG,'-nostdin','-hide_banner','-v','info','-i',path,'-vf','blackdetect=d=0.2:pix_th=0.10,freezedetect=n=-55dB:d=1.0','-an','-f','null','-'],600)
    stderr=proc.stderr.decode('utf-8','replace');metrics['full_decode_ok']=proc.returncode==0
    if proc.returncode:fail('decode','视频未能完整解码')
    blacks=[(float(a),float(b)) for a,b in re.findall(r'black_start:([\d.]+)\s+black_end:([\d.]+)',stderr)]
    freezes=[float(a) for a in re.findall(r'freeze_start:\s*([\d.]+)',stderr)]
    metrics.update(black_ranges=blacks,freeze_starts=freezes)
    try:
        shot_frames=json.loads(Path(result['factory_manifest']).read_text(encoding='utf-8-sig'))['shots']
        if len(shot_frames)!=len(result.get('shots',[])) or any(int(s['last'])<=int(s['first']) for s in shot_frames):
            raise ValueError('invalid shot frames')
    except Exception:
        shot_frames=[]
    def shot_at(second):
        if shot_frames:
            for i,shot in enumerate(shot_frames):
                if float(shot['first'])/25<=second<float(shot['last'])/25:return i
            return None
        total=0.0
        for i,shot in enumerate(result.get('shots',[])):
            total+=float(shot.get('length',0))
            if second<total:return i
        return None
    for a,b in blacks:fail('black_frame',f'{a:.2f}–{b:.2f} 秒黑屏','replace_shot',shot_at(a))
    peak=_run([FFMPEG,'-nostdin','-hide_banner','-i',path,'-vn','-af','volumedetect','-f','null','-'],600)
    match=re.search(r'max_volume:\s*(-?[\d.]+) dB',peak.stderr.decode('utf-8','replace'))
    if not match:fail('peak','无法测量成片峰值')
    else:
        value=float(match.group(1));metrics['peak_dbfs']=value
        if value>-.1 or value<-35:fail('peak',f'音量峰值异常 {value:.2f} dBFS')
    if bgm_enabled:
        measured_loudness=_run([FFMPEG,'-nostdin','-hide_banner','-i',path,'-vn','-af','loudnorm=I=-15:TP=-1.7:LRA=11:print_format=json','-f','null','-'],600)
        try:
            blocks=re.findall(r'\{[^{}]*"input_i"[^{}]*\}',measured_loudness.stderr.decode('utf-8','replace'),re.S)
            loud=json.loads(blocks[-1]);integrated=float(loud['input_i']);true_peak=float(loud['input_tp'])
            if measured_loudness.returncode or not math.isfinite(integrated) or not math.isfinite(true_peak):raise ValueError('无有效数据')
            metrics['integrated_lufs']=integrated;metrics['true_peak_dbtp']=true_peak
            if true_peak> -1.7:fail('peak',f'成片真峰值 {true_peak:.2f} dBTP 超过 -1.7 dBTP')
            if integrated> -12 or integrated< -20:fail('loudness',f'成片整体响度异常 {integrated:.2f} LUFS')
        except (ValueError,KeyError,IndexError,json.JSONDecodeError):fail('loudness','无法独立测量成片响度与真峰值')
    trusted_narration=None
    try:
        audio_manifest=json.loads(Path(result['factory_manifest']).read_text(encoding='utf-8-sig'))
        audio_info=audio_manifest['audio'];audio_stage=Path(audio_manifest['stage']).resolve()
        if bgm_enabled:
            trusted_narration=Path(audio_info['narration_master']).resolve()
            if audio_stage not in trusted_narration.parents or _sha(trusted_narration)!=audio_info['narration_master_sha256']:
                raise ValueError('纯人声文件路径或 SHA 不符')
        elif result.get('audio_evidence_file'):
            doc=json.loads(Path(result['audio_evidence_file']).read_text(encoding='utf-8-sig'))
            if doc.get('sha256')!=digest or Path(doc.get('file') or '').resolve()!=path.resolve():raise ValueError('纯人声证据不匹配')
            trusted_narration=Path(doc['dry_master']).resolve()
            if _sha(trusted_narration)!=doc['dry_master_sha256']:raise ValueError('纯人声 SHA 不符')
        else:
            trusted_narration=Path(audio_info['voice_master']).resolve()
            if audio_stage not in trusted_narration.parents or _sha(trusted_narration)!=audio_info['voice_master_sha256']:raise ValueError('纯人声 SHA 不符')
        metrics['speech_source']={'path':str(trusted_narration),'sha256':_sha(trusted_narration),'kind':'verified_narration'}
    except Exception as e:
        trusted_narration=None;fail('speech','无法核对可信纯人声：'+str(e),'rerecord_line')
    with tempfile.TemporaryDirectory(prefix='film-qc-') as temp:
        wav=Path(temp)/'audio.wav'; proc=_run([FFMPEG,'-nostdin','-v','error','-y','-i',trusted_narration,'-vn','-ar','24000','-ac','1','-c:a','pcm_s16le',wav],300) if trusted_narration else None
        recognized=sense_timestamps(wav) if proc and proc.returncode==0 and wav.exists() else None
        if not recognized:fail('speech','成片音轨 SenseVoice 识别失败','rerecord_line')
        else:
            actual=characters(''.join(recognized.get('tokens',[]))); expected=characters(script_text)
            metrics['asr_text']=actual;metrics['expected_text']=expected
            distance, expected_length, speech_ops = speech_difference(expected,actual)
            substitutions = sum(max(i2-i1,j2-j1) for op,i1,i2,j1,j2 in speech_ops if op=='replace')
            if result.get('cues'):
                timestamps=recognized.get('timestamps',[])
                tokens=recognized.get('tokens',[])
                alignment_ok=len(tokens)==len(actual) and len(timestamps)==len(tokens) and all(len(t)==1 for t in tokens)
                edits=[e for e in speech_ops if e[0] != 'equal']
                cue_indices=set(range(len(result.get('cues',[])))); unidentified=[]
                for edit in edits:
                    if not timestamps or not alignment_ok: unidentified.append(edit); continue
                    idx=min(edit[3],len(timestamps)-1); second=float(timestamps[idx])
                    cue=next((i for i,c in enumerate(result.get('cues',[])) if float(c['start'])<=second<=float(c['end'])),None)
                    if cue is None: unidentified.append(edit)
                    else: cue_indices.add(cue)
                rechecks=[]
                for index in sorted(cue_indices):
                    cue=result['cues'][index]; part=Path(temp)/f'line-{index}.wav'
                    start=max(0.,float(cue['start'])-.05);length=float(cue['end'])-start+.05
                    segment=_run([FFMPEG,'-nostdin','-v','error','-y','-ss',str(start),'-t',str(length),'-i',trusted_narration,'-vn','-ar','24000','-ac','1','-c:a','pcm_s16le',part],120)
                    line_asr=sense_timestamps(part) if segment.returncode==0 and part.is_file() else None
                    if line_asr and part.is_file():
                        detail=confirm_sentence(pcm(part),cue['text'],line_asr)
                    else:
                        detail={'expected':characters(cue['text']),'recognized':'','pcm_sha256':None,'independent_asr':None,'passed':False}
                    rechecks.append({'line_index':index,'start':start,**detail})
                    if not detail['passed']:
                        difference, length, ops = speech_difference(cue['text'], detail['recognized'])
                        substitutions = sum(max(i2-i1,j2-j1) for op,i1,i2,j1,j2 in ops if op == 'replace')
                        if not detail['recognized'] or max(difference, substitutions) >= max(1,(length+1)//2):
                            fail('speech',f'第 {index+1} 句成片语音严重缺失：{detail["recognized"]}','rerecord_line',None,index)
                        else:
                            metrics.setdefault('speech_warnings',[]).append(f'建议听第{index+1}句：{detail["recognized"]}')
                metrics['asr_line_rechecks']=rechecks
                if unidentified:metrics.setdefault('speech_warnings',[]).append('整片语音识别有差异，无法定位，建议听成片')
    subs=result.get('subtitles')
    try:
        caption_manifest=json.loads(Path(result['factory_manifest']).read_text(encoding='utf-8-sig'))
        caption_stage=Path(caption_manifest['stage']).resolve()
        caption_cues=json.loads((caption_stage/'cues.json').read_text(encoding='utf-8-sig'))
        visible_cues=validate_caption_timeline(script_text,subs,caption_cues)
        if result.get('subtitle_file'):
            metrics['subtitle_file_sha256']=validate_caption_srt(result['subtitle_file'],path,visible_cues,result.get('subtitle_sha256'))
    except Exception as e:
        visible_cues=[];fail('subtitle_text','字幕时序或卡片不符合审批稿：'+str(e))
    try:
        from source_ocr import candidates, frame_boxes
        ocr=candidates({'path':str(path),'duration':duration})
        metrics['screen_ocr']=ocr
        if any(row.get('error') for row in ocr): fail('screen_ocr','画面抽帧 OCR 失败','manual')
        with tempfile.TemporaryDirectory(prefix='film-first-') as folder:
            image=Path(folder)/'first.png'
            proc=_run([FFMPEG,'-nostdin','-v','error','-ss','0','-i',path,'-frames:v','1',image])
            if proc.returncode or not image.is_file(): raise ValueError('首帧抽取失败')
            metrics['first_frame_ocr']=frame_boxes([image])[0]
            proof=json.loads(Path(result['factory_manifest']).read_text(encoding='utf-8-sig'))
            brand=proof['branding_check']; asset=Path(brand['brand_asset'])
            rules_path=Path(str(runtime_path('workspace') / 'WHFactory/project/work/wanwuhui_1125/制作规则.json'))
            approved=Path(json.loads(rules_path.read_text(encoding='utf-8-sig'))['branding']['logo_file']).resolve()
            if asset.resolve()!=approved: raise ValueError('商标资产与制作规则不一致')
            metrics.update(worker({'kind':'logo','asset':str(asset),'image':str(image),'box':brand['logo_box']}))
            if metrics['logo_mae']>18 or metrics['logo_correlation']<.90: fail('logo','首帧商标与模板不一致')
            title=''.join(title_lines)
            normalized_title=Path(folder)/'title.png'
            worker({'kind':'title','image':str(image),'box':brand['title_box'],'output':str(normalized_title)})
            title_lines_ocr=frame_boxes([normalized_title])[0]['lines']
            title_ocr=''.join(line['text'].replace(' ','') for line in title_lines_ocr)
            metrics['first_frame_title_ocr']=title_ocr
            expected_title=characters(title); actual_title=characters(title_ocr)
            if not expected_title or expected_title!=actual_title:
                checked=None
                if _small_ocr_difference(expected_title,actual_title):
                    rules=json.loads(rules_path.read_text(encoding='utf-8-sig'));layout=rules['branding']['layout']['08']
                    checked=worker({'kind':'title_match','image':str(image),'lines':title_lines,'accent_word':brand.get('accent_word'),'left':brand['logo_box'][0],
                                    'size':layout['title_px'],'font':str(runtime_path('workspace') / 'WHFactory/project/work/migration_factory/new-episode-font/NotoSerifSC-Black.ttf')})
                metrics['first_frame_title_glyph_check']=checked
                if not checked or not _glyphs_pass(checked,.96,.98,.90,.90):fail('title','首帧 OCR 与标题字形核对未通过','manual')
    except Exception as e: fail('screen_ocr','独立画面 OCR 不可用：'+str(e),'manual')
    try:
        proof=json.loads(Path(result['factory_manifest']).read_text(encoding='utf-8-sig'))
        audio_proof=proof['audio']; stage=Path(proof['stage']).resolve()
        supplemental=None
        if result.get('audio_evidence_file'):
            evidence_path=Path(result['audio_evidence_file']).resolve()
            doc=json.loads(evidence_path.read_text(encoding='utf-8-sig'))
            if bgm_enabled:
                choices=[x for x in doc.get('films',[]) if x.get('original_sha256')==digest and Path(x.get('original') or '').resolve()==path.resolve() and Path(x.get('factory_manifest') or '').resolve()==Path(result['factory_manifest']).resolve()]
                if len(choices)!=1:raise ValueError('补充音轨证据与成片或工程不唯一')
                supplemental=choices[0]['separate_sources']
            else:
                if doc.get('sha256')!=digest or Path(doc.get('file') or '').resolve()!=path.resolve():raise ValueError('补充纯人声证据与成片不匹配')
                supplemental=doc
            metrics['supplemental_audio_evidence']={'path':str(evidence_path),'sha256':_sha(evidence_path)}
        if bgm_enabled:
            stems=[]
            for key in ('voice_master','music_master','mix_master'):
                if supplemental:
                    field={'voice_master':('voice_master','voice_sha256'),'music_master':('music_master','music_sha256'),'mix_master':('mix','mix_sha256')}[key]
                    stem=Path(supplemental[field[0]]).resolve();expected_hash=supplemental[field[1]]
                else:
                    stem=Path(audio_proof[key]).resolve();expected_hash=audio_proof[key+'_sha256']
                if stage not in stem.parents or _sha(stem)!=expected_hash: raise ValueError('母带路径或指纹不符：'+key)
                stems.append(stem)
            metrics['stem_files_verified']=True
            with tempfile.TemporaryDirectory(prefix='film-mix-') as folder:
                actual=Path(folder)/'actual.wav'
                proc=_run([FFMPEG,'-nostdin','-v','error','-y','-i',path,'-vn','-ar','48000','-ac','2','-c:a','pcm_s16le',actual],300)
                if proc.returncode or not actual.is_file(): raise ValueError('无法解码成片音轨')
                if not trusted_narration:raise ValueError('缺少已核人声，不能定位说话区间')
                music_source=Path(audio_proof['source']).resolve()
                if _sha(music_source)!=audio_proof['source_sha256']:raise ValueError('所选配乐文件指纹不符')
                selection=result.get('music_selection') or {}
                if selection.get('track_sha256') and selection['track_sha256']!=audio_proof['source_sha256']:raise ValueError('配乐选择与实际来源不一致')
                reference=Path(folder)/'music-reference.wav'
                eq='highpass=f=65,equalizer=f=125:t=q:w=.8:g=-1.2,equalizer=f=2300:t=q:w=.9:g=-2.5,acompressor=threshold=.21:ratio=1.45:attack=22:release=180'
                proc=_run([FFMPEG,'-nostdin','-v','error','-y','-ss',str(audio_proof.get('start',0)),'-i',music_source,'-t',str(min(10,duration)),'-vn','-af',eq,'-ar','48000','-ac','2','-c:a','pcm_s16le',reference],300)
                if proc.returncode or not reference.is_file():raise ValueError('无法验证所选配乐源')
                effect_path=None; effect_data=audio_proof.get('sound_effects')
                if 'sound_effects_enabled' in result:
                    if effect_data is None or type(effect_data.get('enabled')) is not bool or effect_data['enabled']!=result['sound_effects_enabled']:
                        raise ValueError('特效音开关或分轨记录缺失、不一致')
                if effect_data is not None:
                    effect_path=Path(audio_proof['effects_master']).resolve()
                    if stage not in effect_path.parents or _sha(effect_path)!=audio_proof['effects_master_sha256']:raise ValueError('特效音分轨路径或指纹不符')
                measured=worker({'kind':'mix','voice':str(stems[0]),'music':str(stems[1]),'mix':str(stems[2]),'actual':str(actual),'narration':str(trusted_narration),'music_reference':str(reference),'effects':str(effect_path) if effect_path else None,'events':(effect_data or {}).get('events',[])})
                if effect_data is not None:
                    events=effect_data.get('events',[])
                    if len(events)>6 or any(int(b['frame'])-int(a['frame'])<100 for a,b in zip(events,events[1:])):raise ValueError('特效音数量或间隔不符')
                    if any(sum(x['sha256']==ev['sha256'] for x in events)>2 for ev in events):raise ValueError('单一特效音使用超过两次')
                    if not effect_data.get('enabled') and (events or measured['effect_rms']>1e-7):raise ValueError('特效音关闭时仍有分轨声音')
                    if bool(events)!=(measured['effect_rms']>1e-7):raise ValueError('特效音清单与分轨不符')
                    if measured['effect_outside_events_rms']>1e-6:raise ValueError('声明范围外发现特效音')
                    if events and (not .65<=measured['effect_component_gain']<=1.35 or measured['effect_speaking_gap_db']<6):raise ValueError('成片中未能验证特效分量或特效过响')
                    if measured['effect_min_local_gap_db'] is not None and measured['effect_min_local_gap_db']<6:raise ValueError('说话期间局部特效音高于允许电平')
                    if any(x['aac_correlation']<.65 for x in measured['effect_aac_events']):raise ValueError('最终 AAC 中未验证每条特效音')
                    checks=[]
                    for i,event in enumerate(events):
                        src=Path(event['file']).resolve()
                        if _sha(src)!=event['sha256']:raise ValueError('特效音来源指纹不符')
                        decoded=Path(folder)/f'effect-{i}.wav'
                        proc=_run([FFMPEG,'-nostdin','-v','error','-y','-i',src,'-ar','48000','-ac','2','-c:a','pcm_s16le',decoded],300)
                        if proc.returncode:raise ValueError('无法解码特效音源')
                        check=worker({'kind':'effect_event','effects':str(effect_path),'source':str(decoded),**event})
                        if check['correlation']<.8:raise ValueError('特效音分轨内容或位置与音源不符')
                        checks.append(check)
                    metrics['sound_effects']={'enabled':bool(effect_data.get('enabled')),'count':len(events),'event_checks':checks,'effect_component_gain':measured['effect_component_gain'],'effect_speaking_gap_db':measured['effect_speaking_gap_db']}
                metrics.update(measured)
                metrics['mix_balance_qc_version']=MIX_BALANCE_QC_VERSION
                if not mix_evidence_valid(measured):
                    fail('mix_balance','成片与最终分轨或可信人声不一致，无法确认配乐及配音')
                rules=json.loads(Path(str(runtime_path('workspace') / 'WHFactory/project/work/wanwuhui_1125/制作规则.json')).read_text(encoding='utf-8-sig'))['music']
                target=float(rules['speaking_margin_target_db']); tolerance=float(rules['speaking_margin_tolerance_db'])
                metrics.update(speaking_gap_target_db=target,speaking_gap_tolerance_db=tolerance)
                if not mix_gap_valid(measured['speaking_gap_db'],target,tolerance): fail('mix_balance','说话时人声与配乐电平差不达标')
        else:
            if supplemental:
                voice=Path(supplemental['dry_master']).resolve()
                if _sha(voice)!=supplemental['dry_master_sha256']:raise ValueError('补充人声母带指纹不符')
            else:
                if audio_proof.get('mode') not in ('voice_only','voice_effects'):raise ValueError('现场记录不是人声模式')
                voice=Path(audio_proof['voice_master']).resolve()
                if stage not in voice.parents or _sha(voice)!=audio_proof['voice_master_sha256']:raise ValueError('人声母带指纹不符')
            with tempfile.TemporaryDirectory(prefix='film-voice-') as folder:
                actual=Path(folder)/'actual.wav'
                proc=_run([FFMPEG,'-nostdin','-v','error','-y','-i',path,'-vn','-ar','48000','-ac','2','-c:a','pcm_s16le',actual],300)
                if proc.returncode or not actual.is_file():raise ValueError('无法解码成片音轨')
                if supplemental:
                    normalized=Path(folder)/'verified-voice.wav'
                    proc=_run([FFMPEG,'-nostdin','-v','error','-y','-i',voice,'-ar','48000','-ac','1','-c:a','pcm_s16le',normalized],300)
                    if proc.returncode or not normalized.is_file():raise ValueError('无法转换已核验的人声母带')
                    voice=normalized
                if audio_proof.get('mode')=='voice_effects':
                    effects=Path(audio_proof['effects_master']).resolve();mixed=Path(audio_proof['mix_master']).resolve()
                    for key,f in [('effects_master',effects),('mix_master',mixed)]:
                        if stage not in f.parents or _sha(f)!=audio_proof[key+'_sha256']:raise ValueError('人声特效母带缺失或指纹不符')
                    effect_data=audio_proof.get('sound_effects') or {};events=effect_data.get('events',[])
                    if not effect_data.get('enabled') or result.get('sound_effects_enabled') is False:raise ValueError('人声特效开关不一致')
                    if len(events)>6 or any(int(b['frame'])-int(a['frame'])<100 for a,b in zip(events,events[1:])):raise ValueError('特效数量或间隔不符')
                    if any(sum(x['sha256']==ev['sha256'] for x in events)>2 for ev in events):raise ValueError('单个素材超过两次')
                    if not trusted_narration:raise ValueError('缺少已核人声')
                    measured=worker({'kind':'voice_effects','voice':str(voice),'effects':str(effects),'mix':str(mixed),'actual':str(actual),'narration':str(trusted_narration),'events':events});metrics.update(measured)
                    if measured['voice_only_residual_db']>-20 or measured['narration_voice_residual_db']>-15 or measured['stem_sum_residual_db']>-40:raise ValueError('人声或特效母带与AAC不一致')
                    if bool(events)!=(measured['effect_rms']>1e-7) or measured['effect_outside_events_rms']>1e-6:raise ValueError('特效清单与分轨不一致')
                    if events and (not .65<=measured['effect_component_gain']<=1.35 or any(x['aac_correlation']<.65 for x in measured['effect_aac_events'])):raise ValueError('AAC缺少特效分量')
                    if measured['effect_min_local_gap_db'] is not None and measured['effect_min_local_gap_db']<6:raise ValueError('说话期间局部特效音过响')
                    checks=[]
                    for i,event in enumerate(events):
                        src=Path(event['file']).resolve()
                        if _sha(src)!=event['sha256']:raise ValueError('特效音来源指纹不符')
                        decoded=Path(folder)/f'effect-{i}.wav'
                        if _run([FFMPEG,'-nostdin','-v','error','-y','-i',src,'-ar','48000','-ac','2','-c:a','pcm_s16le',decoded],300).returncode:raise ValueError('无法解码特效音源')
                        check=worker({'kind':'effect_event','effects':str(effects),'source':str(decoded),**event})
                        if check['correlation']<.8:raise ValueError('特效内容或位置不符')
                        checks.append(check)
                    metrics['sound_effects']={'enabled':True,'count':len(events),'event_checks':checks,'effect_component_gain':measured['effect_component_gain']}
                else:
                    if result.get('sound_effects_enabled') is True:raise ValueError('特效开关与人声模式不一致')
                    measured=worker({'kind':'voice_only','voice':str(voice),'actual':str(actual)});metrics.update(measured)
                    if 'sound_effects_enabled' in result:metrics['sound_effects']={'enabled':False,'count':0,'event_checks':[]}
                    if measured['voice_output_correlation']<.98 or measured['voice_only_residual_db']> -30:
                        fail('mix_balance','成片与纯人声母带不一致，可能有其他音频')
            metrics['stem_files_verified']=True
    except Exception as e: fail('mix_evidence','混音母带证据缺失或不一致：'+str(e),'manual')
    if isinstance(subs,list) and subs:
        try:
            from source_ocr import frame_boxes
            with tempfile.TemporaryDirectory(prefix='film-subtitles-') as folder:
                files=[]; raw_files=[]
                for i,sub in enumerate(subs):
                    if 'start' in sub and 'end' in sub: start,end=float(sub['start']),float(sub['end'])
                    elif 'first' in sub and 'last' in sub: start,end=float(sub['first'])/25,float(sub['last'])/25
                    else: raise ValueError('字幕屏缺少时间边界')
                    if start<0 or end<=start or end>duration+.12:raise ValueError('字幕时间超界')
                    img=Path(folder)/f'{i:04}.png'
                    proc=_run([FFMPEG,'-nostdin','-v','error','-ss',str((start+end)/2),'-i',path,'-frames:v','1',img])
                    if proc.returncode or not img.is_file():raise ValueError('字幕抽帧失败')
                    raw_files.append(img)
                    cleaned=Path(folder)/f'{i:04}-contrast.png'
                    worker({'kind':'subtitle','image':str(img),'output':str(cleaned)})
                    files.append(cleaned)
                observed=frame_boxes(files); metrics['subtitle_screen_checks']=[]
                screen_texts=[str(x.get('text') or '') for x in subs]
                expected_screens=display_captions(screen_texts)
                for i,(sub,frame) in enumerate(zip(subs,observed)):
                    lines=frame['lines']
                    for line in lines:
                        x,y,w,h=line['box']
                        if x<0 or y<0 or x+w>frame['width'] or y+h>frame['height']:fail('subtitle_bounds',f'第 {i+1} 屏字幕超出画面')
                    ocr_screens=screen_texts.copy();ocr_screens[i]=''.join(x['text'] for x in lines)
                    actual=''.join(display_captions(ocr_screens)[i].split()); expected=''.join(expected_screens[i].split())
                    matched=bool(expected) and expected == actual
                    glyph_check=None
                    if not matched and _small_ocr_difference(expected,actual):
                        rules=json.loads(Path(str(runtime_path('workspace') / 'WHFactory/project/work/wanwuhui_1125/制作规则.json')).read_text(encoding='utf-8-sig'))
                        layout=rules['branding']['layout']['08']
                        size=_caption_size(layout,visible_cues[i],caption_manifest['branding_check'])
                        glyph_check=worker({'kind':'caption_match','image':str(raw_files[i]),'text':sub['text'],'size':size,'baseline':layout['caption_baseline']})
                        matched=_glyphs_pass(glyph_check,.998,.94,.90,.90)
                    metrics['subtitle_screen_checks'].append({'screen_index':i,'expected':expected,'recognized':actual,'matched':matched,'glyph_check':glyph_check})
                    if not matched:
                        mid=(float(sub['start'])+float(sub['end']))/2 if 'start' in sub else (float(sub['first'])+float(sub['last']))/50
                        cue_index=next((j for j,cue in enumerate(result.get('cues',[])) if float(cue['start'])<=mid<=float(cue['end'])),None)
                        fail('subtitle_ocr',f'第 {i+1} 屏字幕 OCR 未逐字核对通过','rerender',shot_at(mid),cue_index,i)
        except Exception as e: fail('subtitle_ocr','字幕逐屏 OCR 未完成：'+str(e),'manual')
    try:
        from matching import excluded_factory_media
        from factory_product_scope import eligible
        from v2_video import _parent_source
        from visual_index import is_library_footage, verified_warehouse_window
        from source_caption_guard import verify_auto_cleanup
        ranges=result.get('source_ranges') or []
        proof=json.loads(Path(result['factory_manifest']).read_text(encoding='utf-8-sig'))
        records=proof['shots']
        if len(ranges)!=len(records) or not ranges: raise ValueError('来源区间数量与现场镜头不一致')
        indexed=json.loads((DATA/'食品生产素材内容核查.json').read_text(encoding='utf-8-sig'))['items']
        library=Path(str(runtime_path('media_library') / '万物荟工厂')).resolve()
        checked=[]
        for i,(source,rendered) in enumerate(zip(ranges,records)):
            source_file=Path(source['file']).resolve();source_hash=source['sha'].lower(); parent=str(source.get('parent') or source_hash).lower()
            if not source_file.is_file() or _sha(source_file)!=source_hash: raise ValueError(f'第{i+1}镜来源 SHA 不符')
            warehouse = is_library_footage(source_file,'warehouse')
            if result.get('footage_frame_required') and not (warehouse or any(is_library_footage(source_file,kind) for kind in ('owned','external'))):
                raise ValueError(f'第{i+1}镜不是 E 盘登记实拍素材')
            if excluded_factory_media(source_file,source_hash): raise ValueError(f'第{i+1}镜来源在排除名单')
            rows=[x for x in indexed if str(x.get('sha256','')).lower()==source_hash and Path(x.get('file','')).resolve()==source_file]
            eligible_rows=[row for row in rows if eligible(row)]
            owned_cut=_reviewed_owned_cut(source_file,source_hash,library)
            start=float(source['start']);end=float(source['end'])
            if not math.isfinite(start) or not math.isfinite(end) or start<0 or end<=start:raise ValueError(f'第{i+1}镜源区间无效')
            reference=_reviewed_local_reference(source_file,source_hash,start,end,i,result,digest)
            actual_parent,parent_offset=_parent_source(source_file,source_hash)
            if actual_parent.lower()!=parent:raise ValueError(f'第{i+1}镜父来源指纹不符')
            warehouse_review = (verified_warehouse_window(source_file,source_hash,
                                start-parent_offset,end-parent_offset) if warehouse else None)
            if not eligible_rows and not owned_cut and not reference and not warehouse_review:
                raise ValueError(f'第{i+1}镜缺少可核对的允许范围证据')
            row=eligible_rows[0] if eligible_rows else None
            probe=_run([FFPROBE,'-v','error','-show_entries','format=duration','-of','json',source_file])
            media_duration=float(json.loads(probe.stdout)['format']['duration'])
            if start<parent_offset-.15 or end-parent_offset>media_duration+.15:raise ValueError(f'第{i+1}镜源区间超出素材')
            recorded_parent=str(rendered.get('original_sha256') or rendered['key']).lower()
            offset=float(rendered.get('original_offset') or 0)+float(rendered.get('trim') or 0)
            if parent!=recorded_parent or abs(start-offset)>.15 or abs((end-start)-float(rendered['motion']))>.15:raise ValueError(f'第{i+1}镜父 SHA 或源区间不符')
            window_review = None
            if not source_file.is_relative_to(library) and not owned_cut and not reference and not warehouse_review:
                selected = result['shots'][i]
                if (selected.get('cleanup') or {}).get('method') == 'existing_reviewed_crop_or_interval':
                    if not row or not row.get('reviewed'):
                        raise ValueError(f'第{i+1}镜缺少食品范围核查')
                    window_review = _reviewed_external_window(source_file,source_hash,selected,rendered,
                                                             round(start-parent_offset,6),round(end-parent_offset,6))
                else:
                    auto=row.get('automatic_verification') or {};cleanup=auto.get('cleanup') or {}
                    verify_auto_cleanup(source_file,cleanup)
            root_sha=owned_cut['parent_sha256'] if owned_cut else parent
            root_start=start-parent_offset+float(owned_cut['reviewed_span_seconds'][0]) if owned_cut else start
            root_end=root_start+(end-start)
            if any(x['root_sha256']==root_sha and root_start<x['root_end']-.001 and root_end>x['root_start']+.001 for x in checked):
                fail('shot_overlap',f'第{i+1}镜与同片根来源区间重复','replace_shot',i)
            checked.append({'shot_index':i,'source_sha256':source_hash,'parent_sha256':parent,'start':start,'end':end,
                            'root_sha256':root_sha,'root_start':root_start,'root_end':root_end,'owned_review':owned_cut,'reference_review':reference,'external_window_review':window_review,
                            'warehouse_review':warehouse_review})
        metrics['authorized_sources']=checked
    except Exception as e:fail('shot_authorization','来源核对未通过：'+str(e),'manual')
    try:
        proof=json.loads(Path(result['factory_manifest']).read_text(encoding='utf-8-sig'))
        if not metrics.get('authorized_sources'):raise ValueError('来源授权未通过')
        comparisons=[]
        with tempfile.TemporaryDirectory(prefix='film-source-match-') as folder:
            for i,shot in enumerate(proof['shots']):
                source=Path(shot['source'])
                if not source.is_file() or _sha(source)!=shot['key']:raise ValueError(f'第{i+1}镜渲染源 SHA 不符')
                samples=[]
                for j,fraction in enumerate((.2,.5,.8)):
                    source_at=float(shot.get('trim') or 0)+float(shot['motion'])*fraction
                    film_at=(float(shot['first'])+(float(shot['last'])-float(shot['first']))*fraction)/25
                    src=Path(folder)/f'{i}-{j}-source.png'; actual=Path(folder)/f'{i}-{j}-film.png'
                    for target,input_file,second in ((src,source,source_at),(actual,path,film_at)):
                        proc=_run([FFMPEG,'-nostdin','-v','error','-ss',str(second),'-i',input_file,'-frames:v','1',target])
                        if proc.returncode or not target.is_file():raise ValueError(f'第{i+1}镜来源比对抽帧失败')
                    measured=worker({'kind':'visual_match','source':str(src),'film':str(actual),'cutplan':shot})
                    samples.append({'source_seconds':source_at,'film_seconds':film_at,**measured,'matched':measured['inliers']>=10 or (measured['pixel_correlation']>=.94 and measured['pixel_mae']<=18) or (measured['source_std']<=1 and measured['output_std']<=1 and measured['pixel_mae']<=1)})
                comparisons.append({'shot_index':i,'samples':samples})
                if sum(x['matched'] for x in samples)<2:fail('shot_content',f'第{i+1}镜无法与允许素材匹配','replace_shot',i)
        metrics['source_frame_matches']=comparisons
    except Exception as e:fail('shot_content','成片与来源的独立画面匹配未完成：'+str(e),'manual')
    # New productions declare framing explicitly; historic receipts remain readable.
    if result.get('footage_frame_required'):
        try:
            from PIL import Image
            import numpy as np
            frames=[]
            for i,shot in enumerate(proof['shots']):
                f=shot.get('footageFrame') or {};x,y,w,h=map(int,f['rect']);tx,ty,tw,th=map(int,f['titleRect'])
                cx,cy,cw,ch=map(int,f['contentRect']);area=shot['area']
                if not (.78<=w/1080<=.92 and x>=0 and y>=0 and x+w<=1080 and y+h<=1920 and ty+th<=y and tx>=0 and tx+tw<=1080):raise ValueError(f'第{i+1}镜画框或标题位置不合规')
                if f['fit']!='contain' or not 1<=f['borderPx']<=8 or not 8<=f['cornerRadiusPx']<=60 or not f['title'].strip() or f['source']!=shot['source']:raise ValueError(f'第{i+1}镜画框记录不合规')
                if cx<x or cy<y or cx+cw>x+w or cy+ch>y+h or abs(cw/ch-area[2]/area[3])>.01:raise ValueError(f'第{i+1}镜素材被拉伸或越界')
                brand=proof.get('branding_check') or {};logo=brand.get('logo_box') or [];opening=brand.get('title_box') or []
                if len(logo)!=4 or len(opening)!=4 or ty<max(logo[3],opening[3]) or y+h>1400:raise ValueError(f'第{i+1}镜画框与标题、商标或字幕区域冲突')
                overlay_path=Path(shot['frame_overlay']).resolve();graphics=(Path(proof['stage'])/'graphics').resolve()
                if not overlay_path.is_relative_to(graphics) or not overlay_path.is_file():raise ValueError(f'第{i+1}镜画框图层不在工程中')
                t=(float(shot['first'])+float(shot['last']))/50
                with tempfile.TemporaryDirectory(prefix='factory-frame-qc-') as folder:
                    image=Path(folder)/'frame.png'
                    proc=_run([FFMPEG,'-nostdin','-v','error','-ss',str(t),'-i',path,'-frames:v','1',image])
                    if proc.returncode or not image.is_file():raise ValueError('画框抽帧失败')
                    actual=np.asarray(Image.open(image).convert('RGB')).astype(float)
                    base=Image.open(shot['frame_overlay']).convert('RGBA')
                    offset=int(t*25)-int(shot['first']);card_id=None
                    for cid,n in shot['cards']:
                        if offset<int(n):card_id=cid;break
                        offset-=int(n)
                    if card_id is None:raise ValueError('无法定位画框叠加卡')
                    card=Path(proof['stage'])/'graphics'/f'g{card_id:02}.png'
                    expected=np.asarray(Image.alpha_composite(base,Image.open(card).convert('RGBA')).convert('RGB')).astype(float)
                    # Mid-edge checks avoid rounded corners, source pixels, and compression noise.
                    samples=[(x+w//2,y+1),(x+w//2,y+h-2),(x+1,y+h//2),(x+w-2,y+h//2)]
                    diffs=[float(np.abs(actual[b,a]-expected[b,a]).mean()) for a,b in samples]
                    bg=actual[y+h+30:min(y+h+80,1400),100:980]
                    bg_std=float(np.std(bg,axis=(0,1)).max())
                    actual_title=actual[ty:ty+th,tx:tx+tw];expected_title=expected[ty:ty+th,tx:tx+tw]
                    ink=expected_title.mean(axis=2)<90; observed=actual_title.mean(axis=2)<125
                    title_recall=float((ink & observed).sum()/max(1,ink.sum()))
                    passed=max(diffs)<28 and bg_std<12 and int(ink.sum())>20 and title_recall>.9
                    frames.append({'shot_index':i,'seconds':t,'edge_mae':diffs,'background_std':bg_std,'title_recall':title_recall,'passed':passed})
                    if not passed:fail('footage_frame',f'第{i+1}镜解码画框、纯色底或标题校验失败','rerender',i)
            metrics['footage_frame_checks']=frames
        except Exception as e:fail('footage_frame','逐镜画框核验未完成：'+str(e),'rerender')
    # A genuinely still source is different from an encoder freezing moving
    # footage. This check establishes image provenance and motion only; source
    # authorization remains a separate required check.
    freeze_checks=[]
    for a in freezes:
        evidence={'start':a,'passed':False};idx=shot_at(a)
        try:
            ranges=result.get('source_ranges') or []
            if idx is None or idx>=len(ranges):raise ValueError('未核实静止段来源')
            shot=proof['shots'][idx];first=float(shot['first'])/25;last=float(shot['last'])/25
            span=ranges[idx];original=Path(span['file']).resolve()
            if not original.is_file() or _sha(original)!=span['sha']:raise ValueError('静止段原始素材指纹不符')
            from v2_video import _parent_source
            parent,offset=_parent_source(original,span['sha'])
            if (parent.lower()!=str(span['parent']).lower() or parent.lower()!=str(shot.get('original_sha256') or shot['key']).lower() or
                abs(float(span['start'])-(float(shot.get('original_offset') or 0)+float(shot.get('trim') or 0)))>.15 or
                abs((float(span['end'])-float(span['start']))-float(shot['motion']))>.15):raise ValueError('静止段来源时间绑定不符')
            if a<first or a+1>last+.02:raise ValueError('静止段跨镜，不能按单源解释')
            source=Path(shot['source'])
            if not source.is_file() or _sha(source)!=shot['key']:raise ValueError('静止段源指纹不符')
            with tempfile.TemporaryDirectory(prefix='film-freeze-') as folder:
                samples=[]
                for j,t in enumerate((a+.10,a+.90)):
                    source_at=float(shot.get('trim') or 0)+(t-first)*float(shot['motion'])/(last-first)
                    src=Path(folder)/f'{j}-source.png';out=Path(folder)/f'{j}-output.png'
                    for target,input_file,when in ((src,source,source_at),(out,path,t)):
                        proc=_run([FFMPEG,'-nostdin','-v','error','-ss',str(when),'-i',input_file,'-frames:v','1',target])
                        if proc.returncode or not target.is_file():raise ValueError('静止段抽帧失败')
                    match=worker({'kind':'visual_match','source':str(src),'film':str(out),'cutplan':shot})
                    matched=match['inliers']>=10 or (match['pixel_correlation']>=.94 and match['pixel_mae']<=18) or (match['source_std']<=1 and match['output_std']<=1 and match['pixel_mae']<=1)
                    samples.append({'source_seconds':source_at,'film_seconds':t,'matched':matched,**match})
                still=worker({'kind':'still_source','first':str(Path(folder)/'0-source.png'),'second':str(Path(folder)/'1-source.png')})
            evidence.update(shot_index=idx,source_sha256=shot['key'],samples=samples,source_still=still,
                            passed=all(x['matched'] for x in samples) and still['mae']<=.5 and still['changed_fraction']<=.005)
        except Exception as exc:evidence['error']=str(exc)
        freeze_checks.append(evidence)
        if not evidence['passed']:fail('freeze',f'{a:.2f} 秒起连续静止至少一秒','replace_shot',idx)
    metrics['freeze_source_checks']=freeze_checks
    # Inspect source frames with independent WinRT + PP-OCRv5 detectors.
    # Unrecognized candidates need a localized visual answer; high-confidence
    # text is accepted only as a tracked, visually confirmed instrument display.
    try:
        from shot_cleanup import (frames as source_frames, noise_candidates, noise_visual,
                                  qr_boxes, recheck_physical_panel)
        from paddle_ocr import detect_frames, numeric_track
        proof=json.loads(Path(result['factory_manifest']).read_text(encoding='utf-8-sig'))
        if not metrics.get('authorized_sources'): raise ValueError('来源核对未通过，不能验证源画面')
        source_checks=[]
        metrics['source_overlay_checks']=source_checks
        for i,shot in enumerate(proof['shots']):
            source=Path(shot['source']); start=float(shot.get('trim') or 0);length=float(shot['motion'])
            if not source.is_file() or _sha(source)!=shot['key']:raise ValueError(f'第{i+1}镜渲染源 SHA 不符')
            count=max(3,math.ceil(length*2));times=[start+length*(j+.5)/count for j in range(count)]
            with tempfile.TemporaryDirectory(prefix='film-source-') as folder:
                winrt=source_frames(source,times,folder); images=[Path(folder)/f'frame-{j:03d}.png' for j in range(count)]
                paddle=detect_frames(images); reviewed=[];filtered_winrt=[];filtered_paddle=[];outside=[]
                for j,(wr,pr) in enumerate(zip(winrt,paddle)):
                    visible=_visible_source_box(shot,wr['width'],wr['height'])
                    def physical(box):
                        if visible and not _intersects_visible(box,visible):
                            outside.append({'seconds':times[j],'box':box,'visible_source_box':visible});return True
                        evidence=_reviewed_physical_region(source,shot['key'],times[j],box,wr['width'],wr['height'],hash_file=evidence_hash)
                        if evidence:reviewed.append({'seconds':times[j],'box':box,**evidence})
                        return bool(evidence)
                    filtered_winrt.append({**wr,'lines':[line for line in wr['lines'] if not physical(line['box'])]})
                    filtered_paddle.append({**pr,'lines':[line for line in pr['lines'] if not physical(line['box'])],
                                            'detected_boxes':[box for box in pr.get('detected_boxes',[]) if not physical(box)]})
                track=numeric_track(filtered_paddle,times)
                notes=[]; passed=False;reason='';machine_panel=[]
                authorized=(metrics.get('authorized_sources') or [])[i]
                reference=(authorized.get('reference_review') or {}) if authorized else {}
                matches=(metrics.get('source_frame_matches') or [])
                graphic=(reference.get('kind') in ('已批准产品图示','已批准脱敏样张示意') and
                         authorized.get('source_sha256')==shot['key'] and i<len(matches) and
                         sum(bool(x.get('matched')) for x in matches[i]['samples'])>=2)
                if graphic:
                    passed=True;reason='已批准图示原始内容；成片每处文字仍需逐框匹配源帧'
                elif track:
                    reason='自然文字定位模型未通过叠字负例，不能放行'
                selected=result['shots'][i]
                cleanup=selected.get('cleanup') or {}
                if not graphic and cleanup.get('classification')=='physical_panel':
                    from source_caption_guard import verify_auto_cleanup
                    verify_auto_cleanup(selected['file'],cleanup)
                    machine_panel=recheck_physical_panel(source,times,winrt,paddle,qr_boxes(images))
                    if machine_panel:
                        passed=True;reason='复核确认仅保留真实机器面板文字'
                if not (graphic or track or machine_panel):
                    try:
                        candidates=noise_candidates(filtered_paddle)
                        # WinRT-only words are never discarded because PP-OCR missed them.
                        for j,row in enumerate(filtered_winrt):
                            for line in row['lines']:
                                x,y,w,h=line['box']
                                if w>=20 and h>=20:
                                    candidates.append({'frame':j,'width':row['width'],'height':row['height'],'box':line['box'],'text':line['text'],'score':0.0})
                        notes=noise_visual(images,candidates,cpu_when_busy=True)
                        passed=len(notes)==len(candidates) and all(str(x['answer']).strip(' 。！!，,')=='无字' for x in notes)
                        reason='两个 OCR 未发现可读文字，疑似区域已逐框复查' if passed else '未解释的文字区域'
                    except ValueError as e:reason=str(e)
                source_checks.append({'shot_index':i,'source':str(source),'sha256':shot['key'],'sample_seconds':times,'winrt':winrt,'paddle':paddle,'approved_graphic':graphic,'outside_visible_crop':outside,'reviewed_physical_regions':reviewed,'natural_track':track,'machine_panel':machine_panel,'visual_checks':notes,'passed':passed,'reason':reason})
                if not passed:fail('source_overlay',f'第{i+1}镜源画面文字复核不通过：{reason}','replace_shot',i)
        metrics['source_overlay_checks']=source_checks
        if all(x['passed'] for x in source_checks):metrics['source_overlay_verified']=True
    except Exception as e:fail('screen_ocr','源画面字幕水印独立复查未完成：'+str(e),'manual')
    try:
        from paddle_ocr import detect_frames
        frames=metrics['screen_ocr'];screen_times=[float(x['seconds']) for x in frames]
        with tempfile.TemporaryDirectory(prefix='film-output-ppocr-') as folder:
            files=[]
            for i,t in enumerate(screen_times):
                img=Path(folder)/f'{i:03}.png'
                proc=_run([FFMPEG,'-nostdin','-v','error','-ss',str(t),'-i',path,'-frames:v','1',img])
                if proc.returncode or not img.is_file():raise ValueError('成片 PaddleOCR 抽帧失败')
                files.append(img)
            results=detect_frames(files)
            from source_ocr import frame_boxes
            metrics['screen_ocr_boxes']=frame_boxes(files)
            brand=proof['branding_check'];asset=Path(brand['brand_asset'])
            rules=json.loads(Path(str(runtime_path('workspace') / 'WHFactory/project/work/wanwuhui_1125/制作规则.json')).read_text(encoding='utf-8-sig'))
            if asset.resolve()!=Path(rules['branding']['logo_file']).resolve():raise ValueError('商标模板不在制作规则中')
            config=rules['branding'];logo_left=round(1080*config['logo_left_fraction']);logo_top=round(1920*config['logo_top_fraction']);logo_width=round(1080*config['logo_width_fraction'])
            if brand['logo_box'][:3]!=[logo_left,logo_top,logo_left+logo_width]:raise ValueError('商标位置与制作规则不一致')
            layout=rules['branding']['layout']['08'];font=str(runtime_path('workspace') / 'WHFactory/project/work/migration_factory/new-episode-font/NotoSerifSC-Black.ttf')
            proofs=[]
            def measured(job):
                try:return worker(job)
                except (OSError,ValueError,KeyError,TypeError) as exc:return {'error':str(exc)}
            for i,(t,img) in enumerate(zip(screen_times,files)):
                entry={'seconds':t};logo=measured({'kind':'logo','asset':str(asset),'image':str(img),'box':brand['logo_box']})
                size=logo.get('logo_asset_size') or [0,0]
                height=round(size[1]*logo_width/size[0]) if size[0] else 0
                entry['logo']={**logo,'box':brand['logo_box'],'passed':brand['logo_box'][3]==logo_top+height and logo.get('logo_mae',math.inf)<=18 and logo.get('logo_correlation',0)>=.90}
                idx=shot_at(t)
                if idx is not None:
                    shot=(result.get('shots') or [])[idx];rendered=(proof.get('shots') or [])[idx]
                    label=shot.get('label') or ''
                    if label and (not rendered.get('label') or label==rendered.get('label')) and float(rendered['first'])/25<=t<float(rendered['last'])/25:
                        frame=int(t*25)-int(rendered['first']);card_id=None
                        for cid,n in rendered.get('cards',[]):
                            if frame<int(n):card_id=cid;break
                            frame-=int(n)
                        stage=Path(proof['stage']).resolve();card=(stage/'graphics'/('g%02d.png'%card_id)).resolve() if card_id is not None else None
                        if card and card.is_relative_to(stage/'graphics') and card.is_file():
                            card_proof=measured({'kind':'label_match','image':str(card),'text':label,'font':font})
                            label_proof=measured({'kind':'label_match','image':str(img),'text':label,'font':font})
                            entry['label']={**label_proof,'text':label,'card':str(card),'card_sha256':_sha(card),'card_check':card_proof,
                                'passed':label_proof.get('precision',0)>=.99 and label_proof.get('recall',0)>=.90 and card_proof.get('precision',0)>=.99 and card_proof.get('recall',0)>=.90}
                if t<=float(brand.get('title_seconds',0)):
                    title_proof=measured({'kind':'title_match','image':str(img),'lines':title_lines,'accent_word':brand.get('accent_word'),'left':brand['logo_box'][0],'size':layout['title_px'],'font':font})
                    entry['title']={**title_proof,'passed':_glyphs_pass(title_proof,.96,.98,.90,.90) if 'error' not in title_proof else False}
                sample_frame=math.ceil(t*25-1e-7)
                for sub in visible_cues:
                    if sub['first']<=sample_frame<sub['last']:
                        caption=measured({'kind':'caption_match','image':str(img),'text':sub['text'],
                                        'size':_caption_size(layout,sub,brand),'baseline':layout['caption_baseline']})
                        entry['caption']={**caption,'text':sub['text'],'passed':_glyphs_pass(caption,.998,.94,.90,.90) if 'error' not in caption else False}
                        break
                proofs.append(entry)
            metrics['screen_region_proofs']=proofs
        metrics['paddle_screen_ocr']=[{'seconds':t,**r} for t,r in zip(screen_times,results)]
        if len(results)!=len(screen_times):raise ValueError('成片 PaddleOCR 抽帧不完整')
    except Exception as e:fail('screen_ocr','成片 PaddleOCR 独立检测未完成：'+str(e),'manual')
    # Exempt only independently verified overlay pixels at their actual time and position.
    physical_cache={}
    graphic_cache={}
    reconstruction_folder=tempfile.TemporaryDirectory(prefix='film-graphs-')
    reconstruction_cache={}
    def reconstructed_match(shot,t,box,allow_card_content=False):
        """Compare with the actual factory graph and the active, locally uniform card."""
        frame=math.ceil(t*25-1e-7);local=frame-int(shot['first'])
        if local<0 or frame>=int(shot['last']):return None
        remaining=local;card_id=None
        for ident,count in shot['cards']:
            if remaining<int(count):card_id=int(ident);break
            remaining-=int(count)
        if card_id is None:return None
        stage=Path(proof['stage']).resolve();card=stage/'graphics'/f'g{card_id:02}.png'
        if not card.is_file() or (not allow_card_content and not worker({'kind':'card_uniform','card':str(card),'box':box})['uniform']):return None
        cut=Path(str(runtime_path('workspace') / 'WHFactory/project/work/wanwuhui_1125/cut.py'))
        cache_key=(int(shot['first']),frame)
        if cache_key not in reconstruction_cache:
            graph=worker({'kind':'factory_graph','cut':str(cut),'shot':shot})['graph']+f';[out]select=eq(n\\,{local})[frame]'
            ref=Path(reconstruction_folder.name)/f'{frame}-reference.png';actual=Path(reconstruction_folder.name)/f'{frame}-actual.png'
            args=[FFMPEG,'-nostdin','-v','error','-ss',str(shot['trim']),'-t',str(float(shot['motion'])+.04),'-threads','2','-i',shot['source'],
                  '-loop','1','-framerate','25','-i',card,'-filter_complex_threads','2','-filter_complex',graph,'-map','[frame]','-frames:v','1',ref]
            if shot.get('footageFrame'):
                at=args.index('-filter_complex_threads');args[at:at]=['-loop','1','-i',shot['frame_overlay']]
            a=_run(args);b=_run([FFMPEG,'-nostdin','-v','error','-ss',str(t),'-i',path,'-frames:v','1',actual])
            if a.returncode or b.returncode or not ref.is_file() or not actual.is_file():return None
            reconstruction_cache[cache_key]=(ref,actual)
        ref,actual=reconstruction_cache[cache_key]
        match=worker({'kind':'region_match','source':str(ref),'film':str(actual),'box':box})
        return {**match,'card':str(card),'card_sha256':_sha(card),'cut_sha256':_sha(cut),'frame':frame,'local_frame':local}
    try:
        if not visible_cues:raise ValueError('没有通过时序核验的字幕')
        rules=json.loads(Path(str(runtime_path('workspace') / 'WHFactory/project/work/wanwuhui_1125/制作规则.json')).read_text(encoding='utf-8-sig'))
        layout=rules['branding']['layout']['08'];baseline=int(layout['caption_baseline'])
        stage=Path(proof['stage']).resolve()
        checks=[]
        card_texts=display_captions([cue.get('text','') for cue in caption_cues])
        for cue,text in zip(caption_cues,card_texts):
            first,last=int(cue['first']),int(cue['last']);covered=0
            size=_caption_size(layout,cue,proof['branding_check'])
            for shot_index,shot in enumerate(proof['shots']):
                position=int(shot['first'])
                for card_id,count in shot['cards']:
                    end=position+int(count);lo=max(first,position);hi=min(last,end)
                    if lo<hi:
                        covered+=hi-lo;card=stage/'graphics'/f'g{int(card_id):02}.png'
                        checked=worker({'kind':'caption_card','card':str(card),'text':text,'size':size,'baseline':baseline})
                        if not checked['passed']:
                            fail('subtitle_punctuation',f'字幕卡片 {card_id} 与无标点文字的实际字形不一致','rerender',shot_index,None,int(cue['id']))
                        frame=(lo+hi-1)//2;t=frame/25
                        box=checked['box'];roi=[box[0],box[1],box[2]-box[0],box[3]-box[1]]
                        reconstruction=reconstructed_match(shot,t,roi,True)
                        if not reconstruction:raise ValueError(f'第 {cue["id"]} 屏无法重建实际字幕帧')
                        ref,actual=reconstruction_cache[(int(shot['first']),frame)]
                        pixel=worker({'kind':'subtitle_frame_diff','source':str(ref),'film':str(actual),'box':roi})
                        checks.append({'cue_id':cue['id'],'shot_index':shot_index,'frame':frame,'text':text,'card':str(card),'card_sha256':_sha(card),'card_check':checked,'frame_check':pixel})
                        if not pixel['passed']:
                            fail('subtitle_punctuation',f'第 {cue["id"]} 屏实际画面存在未解释的新增字形','rerender',shot_index,None,int(cue['id']))
                    position=end
            if covered!=last-first:raise ValueError(f'第 {cue["id"]} 屏未完整覆盖现场卡片')
        metrics['subtitle_card_checks']=checks
        stream_check=verify_caption_streams(path,proof);metrics['subtitle_stream_check']=stream_check
        if not stream_check['passed']:
            fail('subtitle_punctuation','成片存在与现场字幕切片不一致的画面帧','rerender')
        if _sha(Path(__file__).with_name('caption_display.py'))!=CAPTION_POLICY_SHA256:raise ValueError('字幕规则在质检期间发生变化')
        metrics['subtitle_qc_version']=SUBTITLE_QC_VERSION
        metrics['subtitle_policy_sha256']=CAPTION_POLICY_SHA256
    except Exception as e:
        fail('subtitle_punctuation','无法完成逐卡及实际字幕帧核验：'+str(e),'manual')
    def graphic_explains(frame_index,line):
        box=line.get('box');key=(frame_index,tuple(box or ()),str(line.get('text') or ''))
        if key in graphic_cache:return graphic_cache[key]
        graphic_cache[key]=False
        try:
            if not box:return False
            t=float(metrics['paddle_screen_ocr'][frame_index]['seconds']);idx=shot_at(t)
            checks=metrics.get('source_overlay_checks') or []
            if idx is None or idx>=len(checks) or not checks[idx].get('approved_graphic'):return False
            check=checks[idx];shot=proof['shots'][idx];first=float(shot['first'])/25;last=float(shot['last'])/25
            if not first<=t<last or last<=first:return False
            second=float(shot.get('trim') or 0)+(t-first)*float(shot['motion'])/(last-first)
            rebuilt=reconstructed_match(shot,t,box)
            if rebuilt:
                metrics.setdefault('graphic_output_checks',[]).append({'seconds':t,'source_seconds':second,'box':box,'reconstructed':rebuilt})
                graphic_cache[key]=rebuilt['mae']<=6
                return graphic_cache[key]
            nearest=min(range(len(check['sample_seconds'])),key=lambda j:abs(check['sample_seconds'][j]-second))
            if abs(check['sample_seconds'][nearest]-second)>.35:return False
            sw=check['winrt'][nearest]['width'];sh=check['winrt'][nearest]['height']
            if abs(sw/sh-1080/1920)>.003:return False
            x,y,w,h=box;source_box=[x*sw/1080,y*sh/1920,w*sw/1080,h*sh/1920];sx,sy,ww,hh=source_box
            value=characters(str(line.get('text') or ''));found=None
            if not value:return False
            for row in (check['winrt'][nearest],check['paddle'][nearest]):
                for other in row.get('lines',[]):
                    a,b,c,d=other['box'];inter=max(0,min(sx+ww,a+c)-max(sx,a))*max(0,min(sy+hh,b+d)-max(sy,b))
                    text=characters(str(other.get('text') or ''))
                    similar=bool(text) and (value==text or (len(value)>=2 and value in text) or
                            (min(len(value),len(text))>=3 and difflib.SequenceMatcher(a=value,b=text,autojunk=False).ratio()>=.8))
                    if similar and inter>=.20*min(ww*hh,c*d):found=other;break
                if found:break
            if not found:return False
            with tempfile.TemporaryDirectory(prefix='film-graphic-') as folder:
                src=Path(folder)/'source.png';out=Path(folder)/'film.png'
                for target,input_file,when in ((src,shot['source'],second),(out,path,t)):
                    proc=_run([FFMPEG,'-nostdin','-v','error','-ss',str(when),'-i',input_file,'-frames:v','1',target])
                    if proc.returncode or not target.is_file():return False
                match=worker({'kind':'region_match','source':str(src),'film':str(out),'box':box})
            metrics.setdefault('graphic_output_checks',[]).append({'seconds':t,'source_seconds':second,'box':box,'source_ocr':found,**match})
            graphic_cache[key]=match['mae']<=20
            return graphic_cache[key]
        except (OSError,ValueError,KeyError,TypeError,IndexError,ZeroDivisionError):return False

    def physical_explains(frame_index,line):
        box=line.get('box');key=(frame_index,tuple(box or ()))
        if key in physical_cache:return physical_cache[key]
        physical_cache[key]=False
        try:
            if not box:return False
            t=float(metrics['paddle_screen_ocr'][frame_index]['seconds']);idx=shot_at(t)
            checks=metrics.get('source_overlay_checks') or []
            if idx is None or idx>=len(checks) or not checks[idx].get('passed'):return False
            shot=proof['shots'][idx];source=Path(shot['source']);first=float(shot['first'])/25;last=float(shot['last'])/25
            if not first<=t<last or last<=first:return False
            second=float(shot.get('trim') or 0)+(t-first)*float(shot['motion'])/(last-first)
            # OCR dimensions are from FFmpeg-decoded frames after display rotation.
            sw=checks[idx]['winrt'][0]['width'];sh=checks[idx]['winrt'][0]['height']
            projection=_fill_projection(shot,sw,sh)
            x,y,w,h=box
            if projection:
                px,py,pw,ph=projection['source_rect']
                ox,oy,ow,oh=projection.get('output_rect',[0,0,1080,1920])
                if x<ox or y<oy or x+w>ox+ow or y+h>oy+oh:return False
                source_box=[px+(x-ox)*pw/ow,py+(y-oy)*ph/oh,w*pw/ow,h*ph/oh]
            elif abs(sw/sh-1080/1920)<=.003:
                source_box=[x*sw/1080,y*sh/1920,w*sw/1080,h*sh/1920]
            else:return False
            reviewed=_reviewed_physical_region(source,shot['key'],second,source_box,sw,sh,hash_file=evidence_hash)
            if not reviewed and checks[idx].get('machine_panel'):
                check=checks[idx]
                nearest=min(range(len(check['sample_seconds'])),key=lambda j:abs(check['sample_seconds'][j]-second))
                if abs(check['sample_seconds'][nearest]-second)<=.4:
                    sx,sy,ww,hh=source_box
                    text=characters(str(line.get('text') or ''))
                    for detector in ('winrt','paddle'):
                        for other in check[detector][nearest].get('lines',[]):
                            a,b,c,d=other['box']
                            overlap=max(0,min(sx+ww,a+c)-max(sx,a))*max(0,min(sy+hh,b+d)-max(sy,b))
                            if text and text==characters(str(other.get('text') or '')) and overlap>=.5*min(ww*hh,c*d):
                                reviewed={'region':'已复核的机器面板文字','source_ocr':other}
                                break
                        if reviewed:break
            if not reviewed:return False
            rebuilt=reconstructed_match(shot,t,box)
            if rebuilt:
                metrics.setdefault('physical_output_checks',[]).append({'seconds':t,'source_seconds':second,'box':box,'source_box':source_box,'projection':projection,**reviewed,'reconstructed':rebuilt})
                physical_cache[key]=rebuilt['mae']<=6
                return physical_cache[key]
            with tempfile.TemporaryDirectory(prefix='film-physical-') as folder:
                src=Path(folder)/'source.png';out=Path(folder)/'film.png'
                for target,input_file,when in ((src,source,second),(out,path,t)):
                    args=[FFMPEG,'-nostdin','-v','error','-ss',str(when),'-i',input_file]
                    if target==src and projection:args+=['-vf',projection['filter']]
                    proc=_run(args+['-frames:v','1',target])
                    if proc.returncode or not target.is_file():return False
                match=worker({'kind':'region_match','source':str(src),'film':str(out),'box':box})
            metrics.setdefault('physical_output_checks',[]).append({'seconds':t,'source_seconds':second,'box':box,'source_box':source_box,'projection':projection,**reviewed,**match})
            physical_cache[key]=match['mae']<=20
            return physical_cache[key]
        except (OSError,ValueError,KeyError,TypeError,IndexError,ZeroDivisionError):return False

    def template_explains(frame_index,line):
        box=line.get('box')
        if not box:return False
        proofs=metrics.get('screen_region_proofs') or []
        if frame_index>=len(proofs):return False
        proof_row=proofs[frame_index];value=characters(str(line.get('text') or ''))
        logo=proof_row.get('logo') or {}
        if logo.get('passed') and _inside(box,logo['box']):
            letters=re.sub(r'[^a-z]','',value.lower());chinese=re.sub(r'[^\u3400-\u9fff]','',value)
            known=('香港','萬物薈','万物荟','製造','制造')
            if chinese and any(chinese==x or (len(chinese)>=2 and chinese in x) for x in known):return True
            if len(letters)>=5 and difflib.SequenceMatcher(a=letters,b='visnaturalis').ratio()>=.72:return True
        idx=shot_at(float(metrics['paddle_screen_ocr'][frame_index]['seconds']))
        if idx is not None:
            shot=proof['shots'][idx];frame=shot.get('footageFrame') or {}
            if frame and _inside(box,[frame['titleRect'][0],frame['titleRect'][1],frame['titleRect'][0]+frame['titleRect'][2],frame['titleRect'][1]+frame['titleRect'][3]],5):
                expected=characters(frame['title'])
                if value and value in expected:
                    match=reconstructed_match(shot,float(metrics['paddle_screen_ocr'][frame_index]['seconds']),box,True)
                    if match and match['mae']<=6:return True
        for key in ('label','caption'):
            region=proof_row.get(key) or {}
            if region.get('passed') and region.get('box') and _inside(box,region['box'],12):return True
        label=proof_row.get('label') or {}
        card_check=label.get('card_check') or {}
        if (label.get('box') and _inside(box,label['box'],12) and value and value==characters(label['text']) and
                card_check.get('precision',0)>=.99 and card_check.get('recall',0)>=.90):
            t=float(proof_row['seconds']);idx=shot_at(t)
            match=reconstructed_match(proof['shots'][idx],t,box,True) if idx is not None else None
            if match and match['mae']<=3:
                metrics.setdefault('label_card_checks',[]).append({'seconds':t,'box':box,'text':label['text'],'reconstructed':match})
                return True
        caption=proof_row.get('caption') or {}
        if not caption.get('passed') and caption.get('box') and _inside(box,caption['box'],25):
            try:
                expected=characters(str(caption.get('text') or ''))
                rows=metrics['paddle_screen_ocr'][frame_index]['lines']
                exact=any(characters(str(row.get('text') or ''))==expected and
                          _inside(row.get('box') or [],caption['box'],25) for row in rows)
                if expected and value==expected and exact:
                    t=float(metrics['paddle_screen_ocr'][frame_index]['seconds']);idx=shot_at(t)
                    match=reconstructed_match(proof['shots'][idx],t,box,True) if idx is not None else None
                    if match and match['mae']<=3:
                        metrics.setdefault('caption_card_checks',[]).append({'seconds':t,'text':expected,'box':box,'reconstructed':match})
                        return True
            except (OSError,ValueError,KeyError,TypeError,IndexError):pass
        title=proof_row.get('title') or {}
        title_values=[characters(x) for x in title_lines]
        if not title.get('passed') and value and any(_small_ocr_difference(v,value) or (len(value)>=3 and value in v) for v in title_values):
            try:
                rows=metrics['paddle_screen_ocr'][frame_index]['lines']
                exact=all(any(characters(str(row.get('text') or ''))==v for row in rows) for v in title_values)
                # The independently OCR'd title crop is unaffected by later
                # OCR returning a traditional glyph for a simplified one.
                if characters(metrics.get('first_frame_title_ocr',''))==''.join(title_values):
                    exact=all(any(_small_ocr_difference(v,characters(str(row.get('text') or ''))) for row in rows) for v in title_values)
                idx=shot_at(float(metrics['paddle_screen_ocr'][frame_index]['seconds']))
                checked=title.get('glyphs') or []
                if exact and idx is not None and checked and any(_inside(box,r,26) for r in title.get('boxes',[])):
                    tests=[reconstructed_match(proof['shots'][idx],float(metrics['paddle_screen_ocr'][frame_index]['seconds']),g['box'],True) for g in checked]
                    if all(x and x['mae']<=3 for x in tests):
                        metrics.setdefault('title_card_glyph_checks',[]).append({'seconds':metrics['paddle_screen_ocr'][frame_index]['seconds'],'glyphs':tests,'paddle_exact':True})
                        return True
            except (OSError,ValueError,KeyError,TypeError,IndexError):pass
        if (title.get('passed') and value and any(value==v or _small_ocr_difference(v,value) for v in title_values) and
            any(_inside(box,r,26) for r in title.get('boxes',[]))):return True
        return physical_explains(frame_index,line) or graphic_explains(frame_index,line)
    try:
        unknown=[]
        winrt=metrics.get('screen_ocr_boxes') or []
        paddle=metrics.get('paddle_screen_ocr') or []
        if len(winrt)!=len(paddle):raise ValueError('画面 OCR 定位帧数不一致')
        for i,(left,right) in enumerate(zip(winrt,paddle)):
            t=float(right['seconds'])
            for detector,lines in (('WinRT',left.get('lines',[])),('PaddleOCR',right.get('lines',[]))):
                for line in lines:
                    if detector=='PaddleOCR' and line.get('score',0)<.5:continue
                    value=characters(str(line.get('text') or ''))
                    if not value or template_explains(i,line):continue
                    if detector=='WinRT':
                        x,y,w,h=line['box']
                        cx,cy=_ocr_center(line['box'],left['width'],left['height'],left.get('text_angle'))
                        corroborated=False
                        for other in right.get('lines',[]):
                            a,b,c,d=other['box'];inter=max(0,min(x+w,a+c)-max(x,a))*max(0,min(y+h,b+d)-max(y,b))
                            other_text=characters(str(other.get('text') or ''))
                            similar=(value==other_text or (len(value)>=2 and value in other_text) or
                                     (len(value)>=4 and difflib.SequenceMatcher(a=value,b=other_text,autojunk=False).ratio()>=.65))
                            spatial=(a-2<=cx<=a+c+2 and b-2<=cy<=b+d+2) if left.get('text_angle') is not None else inter>=.15*w*h
                            if spatial and not similar and left.get('text_angle'):
                                label=metrics['screen_region_proofs'][i].get('label') or {}
                                if (other_text and other_text==characters(label.get('text','')) and label.get('passed') and
                                        _inside(other['box'],label['box'],12) and .65<=w/max(c,1)<=1.5):
                                    idx=shot_at(t)
                                    match=reconstructed_match(proof['shots'][idx],t,other['box'],True) if idx is not None else None
                                    similar=bool(match and match['mae']<=3)
                            if spatial and similar and template_explains(i,other):
                                corroborated=True;break
                        if corroborated:continue
                    unknown.append({'seconds':t,'text':line['text'],'box':line.get('box'),'detector':detector})
        metrics['unexplained_ocr']=unknown
        if unknown:fail('screen_ocr','成片发现无法解释的文字：'+str(unknown[:3]),'replace_shot',shot_at(float(unknown[0]['seconds'])))
    except Exception as e:fail('screen_ocr','成片文字分类未完成：'+str(e),'manual')
    try:
        # Detector boxes outside known UI regions cannot be silently ignored,
        # even when its recognizer returns a low confidence or empty string.
        from shot_cleanup import noise_visual
        candidates=[];screen=metrics.get('paddle_screen_ocr') or []
        if not screen:raise ValueError('缺少成片 PaddleOCR 抽帧')
        for i,frame in enumerate(screen):
            t=float(frame['seconds'])
            potential=[line for line in frame['lines'] if line['score']<.5]
            for box in frame.get('detected_boxes',[]):
                x,y,w,h=box
                if not any(x<q[0]+q[2] and q[0]<x+w and y<q[1]+q[3] and q[1]<y+h for q in [line['box'] for line in frame['lines']]):
                    potential.append({'box':box,'text':'','score':0.0})
            for line in potential:
                x,y,w,h=line['box']
                if w<20 or h<20:continue
                if not template_explains(i,line):
                    candidates.append({'frame':i,'width':frame['width'],'height':frame['height'],'box':line['box'],'text':line['text'],'score':line['score']})
        with tempfile.TemporaryDirectory(prefix='film-output-regions-') as folder:
            images=[]
            for i,frame in enumerate(screen):
                img=Path(folder)/f'{i:03}.png';images.append(img)
                if any(c['frame']==i for c in candidates):
                    proc=_run([FFMPEG,'-nostdin','-v','error','-ss',str(frame['seconds']),'-i',path,'-frames:v','1',img])
                    if proc.returncode or not img.is_file():raise ValueError('成片局部复核抽帧失败')
            answers=noise_visual(images,candidates,cpu_when_busy=True)
        metrics['unrecognized_region_checks']=answers
        if len(answers)!=len(candidates) or any(str(x['answer']).strip(' 。！!，,')!='无字' for x in answers):
            fail('screen_ocr','成片低置信文字候选未确认无字','manual')
    except Exception as e:fail('screen_ocr','成片低置信候选复核未完成：'+str(e),'manual')
    # These cannot be inferred from self-reported renderer metadata.
    if not metrics.get('source_overlay_verified'): fail('screen_ocr','源字幕与水印复查未全部通过','manual')
    if 'logo_correlation' not in metrics: fail('title_logo','首帧商标独立视觉核验未完成','manual')
    if (bgm_enabled and 'speaking_gap_db' not in metrics) or (not bgm_enabled and 'voice_only_residual_db' not in metrics): fail('mix_balance','人声与配乐电平差及音乐模式独立核验尚未完成','manual')
    return {'passed':not findings,'sha256':digest,'findings':findings,'metrics':metrics}
