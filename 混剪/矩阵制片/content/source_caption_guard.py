"""Apply only individually reviewed, source-SHA-bound hard-caption crops."""
import json, os
from pathlib import Path
from factory_product_scope import frame_supports_production, enough_production

RULES = Path(os.environ.get('MIXCUT_SOURCE_CAPTION_RULES', Path(__file__).with_name('source_caption_rules.json')))

def _rect(rect, width, height):
    if not isinstance(rect,list) or len(rect)!=4 or any(type(v) is not int for v in rect):
        raise ValueError('字幕核查区域须为四个整数')
    x,y,w,h=rect
    if x<0 or y<0 or w<=0 or h<=0 or x+w>width or y+h>height:
        raise ValueError('字幕核查区域超出源画面')
    return x,y,x+w,y+h

def _intersects(a,b): return a[0]<b[2] and b[0]<a[2] and a[1]<b[3] and b[1]<a[3]
def _contains(a,b): return a[0]<=b[0] and a[1]<=b[1] and a[2]>=b[2] and a[3]>=b[3]

def apply_reviewed_crop(sha, width, height, supplied=None, start=None, end=None):
    data=json.loads(RULES.read_text('utf-8-sig'))
    rows=[r for r in data.get('items',[]) if str(r.get('sha256','')).lower()==sha.lower()]
    if not rows: return supplied, None
    if len(rows)!=1: raise ValueError('同一源字幕核查记录不唯一')
    row=rows[0]
    if row.get('classification')!='burned_narration' or not row.get('review_evidence'):
        raise ValueError('源字幕清理缺少有效人工核查')
    clean=row.get('verified_clean_intervals') or []
    if clean:
        if start is None or end is None or not any(float(a)<=float(start) and float(end)<=float(b) for a,b in clean):
            raise ValueError('源字幕未避开已核干净时段，请选安全时段或替换镜头')
        if row.get('verified_crop') is None:
            if supplied is not None: raise ValueError('已核干净时段不应额外裁切未经核查的主体或标识')
            return None,row
        # A caption-free time window may independently require an audited
        # physical crop to remove product labels or equipment branding.
        from store import sha as file_sha
        evidence=Path(row.get('crop_review_evidence_file') or '')
        if not evidence.is_file() or file_sha(evidence)!=row.get('crop_review_evidence_sha256'):
            raise ValueError('已审裁切证据缺失或指纹变化')
        proof=json.loads(evidence.read_text('utf-8-sig'))
        crop=row['verified_crop'];_rect(crop,width,height)
        if (proof.get('version')!=1 or proof.get('source_sha256')!=str(sha).lower() or
            proof.get('source_dimensions')!=[width,height] or proof.get('crop')!=crop or
            any(v%2 for v in crop) or (supplied is not None and supplied!=crop)):
            raise ValueError('已审裁切与来源、画幅或请求不一致')
        windows=[w for w in proof.get('windows',[]) if float(w['interval'][0])<=float(start) and float(end)<=float(w['interval'][1])]
        if len(windows)!=1 or not windows[0].get('artifacts'):
            raise ValueError('已审裁切没有覆盖请求时间窗')
        for artifact in windows[0]['artifacts']:
            path=Path(artifact['file'])
            if not path.is_file() or file_sha(path)!=artifact['sha256']:
                raise ValueError('已审裁切抽帧或OCR证据已变化')
        return crop,row
    crop=row.get('verified_crop'); box=_rect(crop,width,height)
    if any(v%2 for v in crop): raise ValueError('已核裁切坐标须为偶数')
    if supplied is not None and supplied!=crop:
        raise ValueError('用户裁切与已核字幕安全区域不一致，请重新核查或换镜')
    if not row.get('caption_regions') or not row.get('subject_regions'):
        raise ValueError('缺少字幕或主体区域核查')
    if any(_intersects(box,_rect(r,width,height)) for r in row['caption_regions']):
        raise ValueError('裁切仍包含已核原字幕')
    if any(not _contains(box,_rect(r,width,height)) for r in row.get('protected_regions',[])+row['subject_regions']):
        raise ValueError('裁切会移除来源标记、安全标识或关键主体')
    return crop,row


def verify_auto_cleanup(path, evidence):
    """Validate generated evidence and both content hashes; no manual approval."""
    import hashlib, math
    from shot_cleanup import POLICY
    def digest(file):
        h=hashlib.sha256()
        with Path(file).open('rb') as stream:
            for chunk in iter(lambda:stream.read(1024*1024),b''): h.update(chunk)
        return h.hexdigest()
    if not isinstance(evidence,dict) or evidence.get('policy')!=POLICY or evidence.get('verification_passed') is not True:
        raise ValueError('自动清理证据无效')
    try:
        source=Path(evidence['source_path']); output=Path(path)
        if digest(source)!=evidence['source_sha256'] or digest(output)!=evidence['output_sha256']:
            raise ValueError('自动清理源或输出指纹不符')
        if evidence.get('method')=='window':
            import tempfile
            from shot_cleanup import probe, window_pixel_checks
            from factory_product_scope import MIN_SHOT_SECONDS
            start=float(evidence['start_seconds']); end=float(evidence['end_seconds'])
            before=probe(source); after=probe(output)
            window=Path(evidence['window_input']); inner=evidence['window_evidence']
            if not (math.isfinite(start) and math.isfinite(end) and start>=0 and end-start>=MIN_SHOT_SECONDS and end<=before['duration']+.1):
                raise ValueError('选窗时间无效')
            if digest(window)!=evidence['window_input_sha256'] or inner.get('source_sha256')!=evidence['window_input_sha256'] or Path(inner.get('source_path',''))!=window:
                raise ValueError('选窗输入指纹不符')
            if inner.get('method')!='stream_copy' or abs(after['duration']-(end-start))>.1 or abs(after['duration']-float(evidence['output_duration']))>.1:
                raise ValueError('选窗输出时长或方法无效')
            samples=evidence['sample_seconds']; graphics=evidence['window_graphics']
            if len(samples)<3 or len(graphics)!=len(samples) or not __import__('shot_cleanup').overlay_clear(graphics):
                raise ValueError('选窗图形叠加检查不完整')
            if any(float(t)<0 or float(t)>=after['duration'] for t in samples) or any(float(b)<=float(a) for a,b in zip(samples,samples[1:])):
                raise ValueError('选窗抽帧时间无效')
            with tempfile.TemporaryDirectory(prefix='window-verify-') as folder:
                checks=window_pixel_checks(source,window,start,[samples[0],samples[len(samples)//2],samples[-1]],folder)
            if checks!=evidence['window_pixel_checks']:raise ValueError('选窗映射证据不一致')
            verify_auto_cleanup(output,inner)
            return evidence
        if evidence['start_seconds']!=0 or evidence['end_seconds']<=0 or len(evidence['sample_seconds'])<3:
            raise ValueError('自动清理时间证据不完整')
        samples=evidence['sample_seconds']
        if len(samples)<3 or len(evidence['ocr_before'])!=len(samples) or len(evidence['ocr_after'])!=len(samples):
            raise ValueError('自动清理 OCR 抽帧证据不完整')
        if any(float(t)<0 or float(t)>=float(evidence['end_seconds']) for t in samples) or any(float(b)<=float(a) for a,b in zip(samples,samples[1:])):
            raise ValueError('自动清理抽帧时间无效')
        if len(evidence['paddle_before'])!=len(samples) or len(evidence['paddle_after'])!=len(samples):
            raise ValueError('PaddleOCR 复查证据不完整')
        if len(evidence['qr_before'])!=len(samples) or len(evidence['qr_after'])!=len(samples):
            raise ValueError('二维码抽帧证据不完整')
        if 'qr_before_review' in evidence:
            reviews=evidence['qr_before_review']
            if len(reviews)!=len(samples):raise ValueError('二维码几何复查记录不完整')
            for items,kept in zip(reviews,evidence['qr_before']):
                if [x['box'] for x in items if x.get('decision')=='keep']!=kept:raise ValueError('二维码候选与复查不一致')
                for item in items:
                    if item.get('decision')=='exclude_no_finder_pattern':
                        if item.get('decoded') is not False or item.get('finder_counts')!=[0,0] or item.get('review')!='large_candidate_finder_geometry_v1':raise ValueError('二维码排除证据无效')
                    elif item.get('decision')!='keep':raise ValueError('二维码候选处置未知')
        if evidence.get('classification') in ('maximum_clear_crop','vsr_inpaint','no_text'):
            graphics=evidence.get('graphics_after')
            if not isinstance(graphics,list) or len(graphics)!=len(samples) or not __import__('shot_cleanup').overlay_clear(graphics):
                raise ValueError('图形叠加复查证据不完整')
        if evidence.get('classification') in ('maximum_clear_crop','vsr_inpaint'):
            import tempfile
            from shot_cleanup import (probe, video_signature, detected_regions, clear_crop_candidates,
                crop_pixel_checks, noise_candidates, blur_mean, verify_vsr_pixels)
            before=probe(source);after=probe(output)
            regions=detected_regions(evidence['ocr_before'],evidence['paddle_before'],evidence['qr_before'],before['width'],before['height'])
            if regions!=evidence['detected_regions']:raise ValueError('文字区域证据不一致')
            crops=clear_crop_candidates(regions,before['width'],before['height'],evidence.get('original_size'))
            attempts=evidence.get('crop_attempts') or []
            if len(attempts)>len(crops) or any(x.get('crop')!=crop or not x.get('reason') for x,crop in zip(attempts,crops)):
                raise ValueError('裁切候选记录无效')
            method=evidence.get('method')
            if evidence['classification']=='maximum_clear_crop':
                if len(attempts)>=len(crops):raise ValueError('裁切候选记录缺失')
                crop=crops[len(attempts)]
                if method!='crop' or crop!=evidence['crop'] or evidence.get('blur_boxes'):raise ValueError('裁切区域不是按面积选择的无字区域')
                if (after['width'],after['height'])!=(crop[2],crop[3]):raise ValueError('裁切画幅不符')
                with tempfile.TemporaryDirectory(prefix='crop-verify-') as tmp:
                    actual=crop_pixel_checks(source,output,crop,[samples[0],samples[len(samples)//2],samples[-1]],tmp)
                if actual!=evidence['pixel_checks']:raise ValueError('裁切像素证据不一致')
            else:
                proof=evidence['vsr']
                if method!='vsr' or len(attempts)!=len(crops) or evidence.get('crop') is not None or proof.get('backend')!='VSR-STTN-CUDA':raise ValueError('VSR 路径或裁切顺序无效')
                if (after['width'],after['height'])!=(before['width'],before['height']):raise ValueError('VSR 画幅异常')
                if len(proof['frame_graphics'])!=proof['frame_count'] or any(x.get('status') not in ('absent','present') for x in proof['frame_graphics']):raise ValueError('逐帧图形观察不完整')
                if len(proof['subject_before'])!=len(samples) or not enough_production(proof['subject_before']):raise ValueError('源动作复查不完整')
                if len(proof['quality_after'])!=len(samples) or any(str(x).strip(' 。！!')!='安全' for x in proof['quality_after']):raise ValueError('VSR 质量复查不完整')
                if len(proof['subject_after'])!=len(samples) or not enough_production(proof['subject_after']):raise ValueError('修补后生产动作复查不完整')
                if len(proof['paired_comparisons'])!=len(samples) or any(str(x).strip(' 。！!')!='一致' for x in proof['paired_comparisons']):raise ValueError('修补前后同一时点对比未通过')
                records=proof['vsr_frames']
                if len(records)!=proof['frame_count'] or any(not x.get('outside_unchanged') or x.get('mode')!='sttn' or not x.get('device') or len(x.get('output_sha256',''))!=64 for x in records):raise ValueError('GPU 修补逐帧证据不完整')
                if not (len(proof['frame_ocr'])==len(proof['frame_paddle'])==len(proof['frame_qr'])==proof['frame_count']):raise ValueError('逐帧检测证据不完整')
                for a,b,c,regions_frame in zip(proof['frame_ocr'],proof['frame_paddle'],proof['frame_qr'],proof['frame_regions']):
                    if detected_regions([a],[b],[c],before['width'],before['height'])!=regions_frame:raise ValueError('逐帧掩模与检测框不一致')
                with tempfile.TemporaryDirectory(prefix='vsr-verify-') as tmp:
                    if verify_vsr_pixels(source,output,proof,tmp)!=proof['pixel_metrics']:raise ValueError('VSR 逐帧像素证据不一致')
            if abs(after['duration']-before['duration'])>.1 or abs(before['duration']-float(evidence['end_seconds']))>.1 or after['subtitle_streams']:raise ValueError('处理时间或字幕轨无效')
            if video_signature(source)!=evidence['source_video_sha256'] or video_signature(output)!=evidence['output_video_sha256']:raise ValueError('处理视频指纹不符')
            if any(row.get('lines') for row in evidence['ocr_after']) or any(evidence['qr_after']):raise ValueError('处理后检出文字或二维码')
            candidates=noise_candidates(evidence['paddle_after']);checks=evidence['noise_after']
            if len(candidates)!=len(checks):raise ValueError('处理后文字候选未复核')
            for candidate,check in zip(candidates,checks):
                if any(check.get(k)!=candidate.get(k) for k in ('frame','box','text','score')) or str(check.get('answer','')).strip(' 。！!，,')!='无字':raise ValueError('处理后文字候选未排除')
            if len(evidence['visual_after'])!=3 or any(not str(x).strip().startswith('无字') for x in evidence['visual_after']):raise ValueError('处理后视觉文字复查失败')
            if len(evidence['subject_after'])!=3 or sum(frame_supports_production(x) for x in evidence['subject_after'])<2:
                raise ValueError('处理后生产动作复查不足两帧')
            blur=float(evidence['blur_output']);original=float(evidence['blur_source'])
            if not math.isfinite(blur) or not math.isfinite(original) or blur>20 or blur>max(original*1.30,original+2):raise ValueError('处理后清晰度不合格')
            if abs(blur_mean(source,evidence.get('crop'))-original)>0.001 or abs(blur_mean(output)-blur)>0.001:raise ValueError('清晰度证据不一致')
            scale=min(1080/after['width'],1920/after['height'])
            if scale>2 or abs(scale-float(evidence['display_scale_1080_contain']))>1e-9:raise ValueError('成片显示尺寸不合格')
            return evidence
        if evidence.get('classification')=='physical_panel':
            from shot_cleanup import probe, video_signature, physical_panel_candidates, blur_mean
            if evidence.get('method')!='stream_copy' or evidence['ocr_before']!=evidence['ocr_after'] or evidence['paddle_before']!=evidence['paddle_after'] or evidence['qr_before']!=evidence['qr_after']:
                raise ValueError('面板原图与复查不一致')
            if not physical_panel_candidates(evidence['ocr_before'],evidence['paddle_before'],evidence['qr_before']):
                raise ValueError('面板文字不在安全范围或包含二维码')
            if any(len(evidence[k])!=len(samples) or any(str(x).strip(' 。！!')!='安全' for x in evidence[k]) for k in ('visual_before','visual_after')):
                raise ValueError('面板视觉检查不完整')
            before=probe(source);after=probe(output)
            if abs(before['duration']-float(evidence['end_seconds']))>.1 or abs(after['duration']-before['duration'])>.1 or after['subtitle_streams'] or (before['width'],before['height'])!=(after['width'],after['height']):raise ValueError('面板输出时间或画幅异常')
            if video_signature(source)!=evidence['source_video_sha256'] or video_signature(output)!=evidence['output_video_sha256'] or evidence['source_video_sha256']!=evidence['output_video_sha256']:raise ValueError('面板视频流指纹不符')
            sb=float(evidence['blur_source']);ob=float(evidence['blur_output'])
            if not math.isfinite(sb) or not math.isfinite(ob) or ob>20 or ob>max(sb*1.30,sb+2) or abs(blur_mean(source)-sb)>.001 or abs(blur_mean(output)-ob)>.001:raise ValueError('面板清晰度证据异常')
            return evidence
        if len(evidence['visual_before'])!=3 or len(evidence['visual_after'])!=3:
            raise ValueError('自动清理视觉复查证据不完整')
        if evidence.get('method')!='stream_copy':raise ValueError('当前只允许逐包保持原图的视频流')
        from shot_cleanup import probe, video_signature, noise_candidates
        if evidence.get('visual_regions_reused_after_identical_video') and (evidence['paddle_before']!=evidence['paddle_after'] or evidence['ocr_before']!=evidence['ocr_after']):
            raise ValueError('前后 OCR 不一致，不能复用视觉复核')
        classification=evidence.get('classification')
        if classification=='no_text':
            if any(x.get('lines') for x in evidence['ocr_before']+evidence['ocr_after']):raise ValueError('WinRT OCR 发现未解释文字')
            if any(evidence['qr_before']) or any(evidence['qr_after']):raise ValueError('原片或输出检出二维码')
            if any(not str(x).strip().startswith('无字') for x in evidence['visual_before']+evidence['visual_after']):raise ValueError('视觉无法确认无字')
            for key in ('before','after'):
                candidates=noise_candidates(evidence['paddle_'+key]); checks=evidence['noise_'+key]
                if len(candidates)!=len(checks):raise ValueError('PaddleOCR 候选未完整复核')
                for candidate,check in zip(candidates,checks):
                    if any(check.get(k)!=candidate.get(k) for k in ('frame','box','text','score')) or str(check.get('answer','')).strip(' 。！!，,')!='无字':
                        raise ValueError('PaddleOCR 候选区域未核实无字')
        else:raise ValueError('文字分类不受支持')
        if video_signature(source)!=evidence['source_video_sha256'] or video_signature(output)!=evidence['output_video_sha256'] or evidence['source_video_sha256']!=evidence['output_video_sha256']:
            raise ValueError('自动清理视频流与原片不一致')
        before=probe(source);after=probe(output)
        if abs(before['duration']-float(evidence['end_seconds']))>.1 or abs(after['duration']-before['duration'])>.1 or after['subtitle_streams'] or (before['width'],before['height'])!=(after['width'],after['height']):
            raise ValueError('自动清理输出时长、画幅或字幕轨异常')
        blur=float(evidence['blur_output']); original=float(evidence['blur_source'])
        if not math.isfinite(blur) or not math.isfinite(original) or blur>20 or blur>max(original*1.30,original+2): raise ValueError('自动清理清晰度不合格')
    except (KeyError,TypeError,OSError) as exc:
        raise ValueError('自动清理证据缺失') from exc
    return evidence
