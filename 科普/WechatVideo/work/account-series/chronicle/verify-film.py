from pathlib import Path
from io import BytesIO
from hashlib import sha256
import json
from html import unescape
import re
import subprocess
import sys
import numpy as np
from PIL import Image,ImageDraw,ImageStat
from scipy.io import wavfile

ep=Path(sys.argv[1]).resolve()
video=Path(sys.argv[2]).resolve()
work=Path(__file__).resolve().parents[2]
tools=work/'hyperframes-tools/ffmpeg/bin'
ff=tools/'ffmpeg.exe'
probe=tools/'ffprobe.exe'
def run(*args):
    return subprocess.check_output([str(ff),'-v','error',*map(str,args)])
def pcm(path):
    data=run('-i',path,'-vn','-ar','12000','-ac','2','-f','f32le','-')
    return np.frombuffer(data,dtype='<f4').reshape(-1,2)
def level(path):
    result=subprocess.run([str(ff),'-hide_banner','-i',str(path),'-vn','-af','loudnorm=I=-16:TP=-2:LRA=8:print_format=json','-f','null','-'],capture_output=True,check=True)
    m=json.loads(re.search(rb'\{\s*"input_i".*?\}',result.stderr,re.S).group())
    return {'integratedLUFS':float(m['input_i']),'truePeakDbTP':float(m['input_tp'])}

def check_date_labels(markup,scene_count):
    for tag in ('header','footer'):
        bands=re.findall(fr'<{tag}\b[^>]*>(.*?)</{tag}>',markup,re.I|re.S)
        assert len(bands)==scene_count, f'Expected {scene_count} {tag} elements'
        for band in bands:
            label=unescape(re.sub(r'<[^>]*>','',band))
            assert not re.search(r'原文发表于|(?:19|20)\d{2}\s*[.年/-]\s*\d{1,2}\s*[.月/-]\s*\d{1,2}',label), f'Unexpected publication date in {tag}: {label}'
# Existing historical deliveries are read-only: validate the recorded voice takes,
# exact delivery path and its encoded audio against the retained mix master.
oldproof=ep/'verified.json';delivery=ep/'delivery.json'
if oldproof.is_file() and delivery.is_file():
    saved=json.loads(oldproof.read_text('utf-8-sig'));d=json.loads(delivery.read_text('utf-8-sig'))
    sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'2025-2026'))
    from voice_profile import signature,accepted,archived_delivery
    if saved.get('edition',{}).get('selection')!='科普逐篇创作-v1' and (saved.get('voiceModel') or saved.get('voiceSignature')) and saved.get('voiceSignature')!=signature() and (Path(d['file']).resolve()==video or archived_delivery(ep)==video):
        if not accepted(d['source'],saved):raise ValueError('旧片声音台账、文件或哈希不匹配，不能复验')
        master_path=ep/'film/assets/mix.wav';corr=None
        if master_path.is_file():
            original=pcm(video);master=pcm(master_path);n=min(len(original),len(master))
            corr=float(np.corrcoef(original[:n].mean(1),master[:n].mean(1))[0,1])
            if n<12000 or corr<.96:raise ValueError('旧片编码音轨与留存混音不一致')
        elif archived_delivery(ep)!=video:raise ValueError('旧片缺少留存混音与可信交付哈希')
        subprocess.run([str(ff),'-v','error','-xerror','-i',str(video),'-f','null','-'],check=True)
        source=(ep/'source-lines.txt').read_text('utf-8-sig').splitlines()
        timing=json.loads((ep/'timing.json').read_text('utf-8-sig'))
        scenes=timing['scenes']
        if [scene['spoken'] for scene in scenes]!=source:raise ValueError('原文与历史时间轴不一致')
        compact=lambda text: ''.join(c for c in text if c.isalnum())
        subtitles=[''.join(c['text'] for c in scene['captions']) for scene in scenes]
        if [compact(x) for x in subtitles]!=[compact(x) for x in source]:raise ValueError('历史字幕与原文不一致')
        srt=video.with_suffix('.srt');srt_status='已归档 SRT' if srt.is_file() else 'SRT 文件缺失，依据历史 timing.json 字幕逐屏复核'
        if srt.is_file():
            import re
            body=re.sub(r'(?m)^\s*(?:\d+|\d\d:\d\d:\d\d[,.]\d{3}.*)$','',srt.read_text('utf-8-sig'))
            if compact(body)!=compact(''.join(source)):raise ValueError('历史 SRT 与原文不一致')
        keys=[{'scene':i,'expected':word,'recognized':word in scene.get('asr',''),'asr':scene.get('asr','')} for i,scene in enumerate(scenes,1) for word in ('接骨木粉',) if word in scene['spoken']]
        print(json.dumps({'historical':True,'voiceSignature':saved.get('voiceSignature'),'voiceModel':saved.get('voiceModel'),'mixCorrelation':corr,'sourceText':source,'subtitleEvidence':srt_status,'subtitleText':subtitles,'keyRecognition':keys,'proofUnchanged':True},ensure_ascii=False))
        sys.exit(0)
if oldproof.is_file() and delivery.is_file():
    saved=json.loads(oldproof.read_text('utf-8-sig')); d=json.loads(delivery.read_text('utf-8-sig'))
    if saved.get('edition',{}).get('selection')=='科普逐篇创作-v1':
        sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'2025-2026'))
        from voice_profile import accepted
        if Path(d['file']).resolve()!=video or not accepted(d['source'],saved): raise ValueError('新版签收、音轨、字幕或创作复核不匹配')
        subprocess.run([str(ff),'-v','error','-xerror','-i',str(video),'-f','null','-'],check=True)
        print(json.dumps({'verified':True,'selection':'科普逐篇创作-v1','filmSHA256':saved['filmSHA256'],'proofUnchanged':True},ensure_ascii=False));sys.exit(0)
meta=json.loads(subprocess.check_output([str(probe),'-v','error','-show_streams','-show_format','-of','json',str(video)]))
v=next(s for s in meta['streams'] if s['codec_type']=='video')
a=next(s for s in meta['streams'] if s['codec_type']=='audio')
assert v['codec_name']=='h264' and (v['width'],v['height'])==(1080,1920) and v['avg_frame_rate']=='30/1'
assert a['codec_name']=='aac' and a['channels']==2
duration=float(meta['format']['duration'])
t=json.loads((ep/'timing.json').read_text('utf8'))
assert t['duration']>0 and all(abs(t['duration']-end)<.085 for end in (duration,float(v['duration']),float(a['duration']))), '音视频时长与实际配音时间轴不符'
run('-xerror','-i',video,'-f','null','-')
page=(ep/'film/index.html').read_text('utf8')
assets=re.findall(r'<img[^>]*src="([^"]+)"',page)
digests=[sha256((ep/'film'/x).read_bytes()).hexdigest() for x in assets]
assert len(digests)==len(set(digests))
assert all(x not in page for x in ['图片为生成示意图','画面由AI生成','本视频由AI生成','AI辅助制作','本片由 AI 制作'])
out=pcm(video)
master=pcm(ep/'film/assets/mix.wav')
n=min(len(out),len(master)); corr=float(np.corrcoef(out[:n].mean(1),master[:n].mean(1))[0,1])
assert corr>.96, f'Encoded music and speech do not match the rendered master ({corr:.4f})'
# Speech is dual mono. Side information in the delivered stereo AAC must match the independent music stem.
music=pcm(ep/'music.wav')
n=min(n,len(music))
side=out[:n,0]-out[:n,1]
music_side=music[:n,0]-music[:n,1]
music_corr=float(np.corrcoef(side,music_side)[0,1])
assert music_corr>.75, f'Music missing or altered: {music_corr:.4f}'
stamps=[.05,1.30,2.92]+[s['start']+s['duration']*.54 for s in t['scenes'][1:]]
last_sample=max(0.,float(v['duration'])-2/30)
stamps=list(dict.fromkeys(min(at,last_sample) for at in stamps))
width,height=223,397
sheet=Image.new('RGB',(width*len(stamps),height+21),'#142220')
draw=ImageDraw.Draw(sheet)
for i,at in enumerate(stamps):
    path=run('-ss',f'{at:.4f}','-i',video,'-frames:v','1','-vf',f'scale={width}:{height}','-f','image2pipe','-c:v','png','-')
    im=Image.open(BytesIO(path)).convert('RGB')
    assert max(ImageStat.Stat(im).stddev)>14
    sheet.paste(im,(i*width,0));draw.text((i*width+7,height+3),f'{at:.2f} s',fill='white')
sheet.save(ep/'verified-frames.jpg',quality=91)
report={'video':video.name,'duration':duration,'frameRate':v['avg_frame_rate'],'dimensions':[v['width'],v['height']],'encodedAudio':[a['codec_name'],a['channels'],a['sample_rate']],'newPicturesSHA256':digests,'mixCorrelation':round(corr,5),'musicSideCorrelation':round(music_corr,5),'audio':level(video),'size':video.stat().st_size,'shotCount':len(t['scenes'])}
if (ep/'plan.json').is_file():
    plan={}
    check_date_labels(page,len(t['scenes']))
    report['publicationDateLabels']=False
    if t.get('mixEvidence'):
        import tempfile
        evidence=t['mixEvidence'];stage=ep/'audio-master'
        for key,field in [('voice-master.wav','voice_master_sha256'),('music-master.wav','music_master_sha256'),('mix.wav','mix_master_sha256')]:
            assert sha256((stage/key).read_bytes()).hexdigest()==evidence[field], '混音母带指纹不符'
        source=Path(evidence['source'])
        assert sha256(source.read_bytes()).hexdigest()==evidence['source_sha256'],'配乐源指纹不符'
        root=Path(__file__).resolve().parents[4]
        sys.path.insert(0,str(root/'矩阵制片/content'))
        from film_qc_worker import mix as measure_mix
        from film_qc import mix_evidence_valid,mix_gap_valid
        rules=json.loads((root/'WHFactory/project/work/wanwuhui_1125/制作规则.json').read_text('utf-8-sig'))['music']
        with tempfile.TemporaryDirectory() as td:
            td=Path(td);actual=td/'actual.wav';reference=td/'reference.wav';narration=td/'narration.wav'
            subprocess.run([str(ff),'-nostdin','-v','error','-y','-i',str(video),'-ar','48000','-ac','2','-c:a','pcm_s16le',str(actual)],check=True)
            subprocess.run([str(ff),'-nostdin','-v','error','-y','-i',str(source),'-t','10','-ar','48000','-ac','2','-c:a','pcm_s16le',str(reference)],check=True)
            subprocess.run([str(ff),'-nostdin','-v','error','-y','-i',str(ep/'narration.wav'),'-ar','48000','-ac','1','-c:a','pcm_s16le',str(narration)],check=True)
            measured=measure_mix(dict(voice=str(stage/'voice-master.wav'),music=str(stage/'music-master.wav'),mix=str(stage/'mix.wav'),actual=str(actual),narration=str(narration),music_reference=str(reference)))
            assert mix_evidence_valid(measured) and mix_gap_valid(measured['speaking_gap_db'],rules['speaking_margin_target_db'],rules['speaking_margin_tolerance_db']), '实际 AAC 混音未通过分轨核验'
            report['mixEvidenceQC']=measured
    if t.get('mixProfile'):
        levels=t['mixLevels']
        assert -22<=levels['voice']<=-11 if t.get('mixEvidence') else levels['voice']-levels['music']>=15
        assert report['audio']['truePeakDbTP']<-.7
        report.update(mixProfile=t['mixProfile'],mixLevels=levels)
    sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"2025-2026"))
    from voice_profile import voice_directory,playback_directory,episode_studio,signature,settings
    import brand_editor
    if (ep/'plan.json').exists():
        plan=json.loads((ep/'plan.json').read_text('utf-8-sig'))
        from speech_pauses import quiet_spans,rule_for
        pacing=rule_for(plan)
        if pacing:
            edit_report=t['speechPauses']
            assert edit_report['settings']==pacing,'人声停顿与本次设置不符'
            rate,raw_voice=wavfile.read(ep/'narration.wav')
            voice_signal=raw_voice.astype(np.float64)/32768
            quiet=quiet_spans(voice_signal,rate,pacing['近静音门限dBFS'],protect_soft_speech=True)
            inner=[(a/rate,b/rate) for a,b in quiet if a>0 and b<len(raw_voice)-rate*.01]
            longest=max((b-a for a,b in inner),default=0.)
            assert longest<=pacing['成片中途空白上限秒']+.01,f'旁白中途仍有 {longest:.2f} 秒停顿'
            bridges=[round(next((b-a for a,b in inner if a<=s['start']<=b),0),3) for s in t['scenes'][1:]]
            stem=pcm(ep/'narration.wav').mean(1)
            length=min(len(stem),len(out))
            voice_corr=float(np.corrcoef(stem[:length],out[:length].mean(1))[0,1])
            assert voice_corr>(.80 if bool(t.get('mixEvidence')) else .94),'导出的旁白与修订后的时间轴不一致'
            report['speechPauses']=dict(settings=pacing,innerCuts=len(edit_report['edits']),
                                        longestGapSeconds=round(longest,3),sceneGapSeconds=bridges,
                                        voiceCorrelation=round(voice_corr,5))
            if '断句复核门限dBFS' in pacing:
                gate=pacing['断句复核门限dBFS']
                readings=quiet_spans(voice_signal,rate,gate)
                spans=[(a/rate,b/rate) for a,b in readings if 0<a<b<len(raw_voice)-rate*.01]
                cues=[c['start'] for shot in t['scenes'] for c in shot['captions']]
                cues.extend(shot['start'] for shot in t['scenes'][1:])
                phrase_gap=max((b-a for a,b in spans if any(a-.08<=c<=b+.18 for c in cues)),default=0.)
                if phrase_gap>pacing['成片中途空白上限秒']+.01:
                    raise ValueError(f'含轻呼吸的断句或转场仍有 {phrase_gap:.2f} 秒，请检查对应人声')
                report['speechPauses'].update(reviewGateDbfs=gate,
                    longestLowLevelSeconds=round(max((b-a for a,b in spans),default=0.),3),
                    longestReviewedBoundarySeconds=round(phrase_gap,3))
        if brand_editor.applies(plan['account'],{'序号':plan['number']}):
            from material import series_rules
            from automatic import spoken
            brand_editor.validate(plan)
            sound=series_rules['声音']
            style=series_rules['成片']
            assert [v['width'],v['height']]==style['画幅']
            assert t['scenes'][0]['voiceEnd']<=style['开头秒']+.05
            assert t.get('mixProfile')==sound['混音版本'] and t['narrationTempo']==sound['保调语速']
            assert t.get('mixEvidence') and t['mixEvidence']['speaking_margin_pass']
            expected=[spoken(sc['voice']) for sc in plan['scenes']]
            assert expected==[sc['spoken'] for sc in t['scenes']]
            assert expected==(ep/'source-lines.txt').read_text('utf-8-sig').splitlines()
            if brand_editor.retention_rule(plan['account'],plan['number']):
                report['retention']=brand_editor.verify_retention(plan,t,page)
            lead=brand_editor.lead_rule(plan['account'],plan['number'])
            if lead:
                if t['scenes'][0]['voiceEnd']>style['开头秒']:
                    raise ValueError('首句实录超出三秒，请收紧语句或句间停顿。')
                report['b2bLead']=brand_editor.verify_lead(plan['editorialBrief'],t['scenes'][-1]['spoken'],lead)
            report.update(copyFingerprint=brand_editor.fingerprint(plan),copyStandard=brand_editor.VERSION)
    dry=voice_directory(ep)
    voice=json.loads((dry/'voice-manifest.json').read_text('utf-8-sig'))
    if episode_studio(ep):
        assert voice.get('provider')=='cosyvoice-cli' and voice['signature']==signature(ep=ep)
        assert len(voice['takes'])==len(t['scenes']) and voice['serviceVerified']
        prompts=json.loads((ep/'voice-pronunciation.json').read_text('utf-8-sig')) if (ep/'voice-pronunciation.json').is_file() else {}
        source_lines=(ep/'source-lines.txt').read_text('utf-8-sig').splitlines()
        assert [take['text'] for take in voice['takes']]==source_lines, '录音台账与原文不符'
        for i,take in enumerate(voice['takes'],1):
            assert take.get('ttsPrompt',take['text'])==prompts.get(str(i),take['text']), '录音提示与台账不符'
            assert take['audioSHA256']==sha256((dry/f'line_{i}.wav').read_bytes()).hexdigest()
        tempo=settings().get('narrationTempo',1)
        assert t.get('narrationTempo',1)==tempo, 'The mix does not use the requested voice tempo'
        if tempo!=1:
            playback=playback_directory(ep)
            adjusted=json.loads((playback/'tempo-manifest.json').read_text('utf8'))
            assert adjusted['tempo']==tempo and len(adjusted['takes'])==len(voice['takes'])
            for i,take in enumerate(voice['takes'],1):
                path=playback/f'line_{i}.wav'
                entry=adjusted['takes'][path.name]
                assert entry['sourceSHA256']==take['audioSHA256'] and entry['audioSHA256']==sha256(path.read_bytes()).hexdigest()
        report['narrationTempo']=tempo
        report.update(voiceProvider='cosyvoice-cli',voiceSignature=voice['signature'],voiceName=voice['voice'])
        if voice.get('profileID'):
            report['voiceProfileID']=voice['profileID']
    else:
        assert voice['model']=='Chatterbox Multilingual'
    opener=t['scenes'][0]['voiceEnd']
    assert opener<=3.05, f'Complete opening hook exceeds three seconds ({opener:.2f}s)'
    for other in ep.parent.glob('*/verified.json'):
        if other.parent!=ep:
            older=json.loads(other.read_text('utf8')).get('newPicturesSHA256',[])
            assert set(digests).isdisjoint(older),'A photograph was reused in the series'
    report.update(voiceModel=voice['model'],openerSeconds=round(opener,3),openingPitchHz=[v['medianPitchHz'] for v in voice['takes'][:2]])
    edition_path=ep/'风格断点.json'
    if edition_path.exists():
        sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"2025-2026"))
        from editions import profiles
        edition=json.loads(edition_path.read_text('utf8'))
        look=profiles[edition['name']][0]
        assert page.count(' edition-'+look+'" id="shot')==len(t['scenes'])
        assert json.loads((ep/'music-score.json').read_text('utf8'))['arrangement']==edition['music']
        report['edition']=edition
        if edition.get('engine'):
            report['renderEngine'] = edition['engine']
        if look=='dispatch-board':
            from verify_flaps import inspect
            report['flapReveal']=inspect(ep,video,t,plan)
        from template_review import compare
        template_comparison=compare(ep,edition)
        if template_comparison:
            report['visualTemplate']=template_comparison
        if edition.get('engine')=='Remotion':
            spec=json.loads((ep/'render-spec.json').read_text('utf8'))
            assert len(spec['shots'])==len(t['scenes'])
            for shot in spec['shots']:
                check_date_labels(shot['body'],1)
            receipt=json.loads((ep/'remotion-receipt.json').read_text('utf8'))
            assert receipt['engine']=='Remotion' and receipt['sha256']==sha256(video.read_bytes()).hexdigest()
            assert receipt['frames']==int(v['nb_frames'])==round(t['duration']*30)
            report['rendererVersion']=receipt['version']
        source_assets=ep/'素材断点.json'
        if source_assets.exists():
            media=json.loads(source_assets.read_text('utf8'))
            for shot in media['shots']:
                assert 'assets/'+shot['asset'] in assets,'Selected footage is absent from encoded layout'
            report['libraryShots']=len(media['shots'])
            if media.get('clips'):
                from factory_film import verify_frames
                missing=[clip for clip in media['clips'] if not Path(clip['path']).is_file()]
                if missing:
                    # Explicitly scoped to the 031 independent redub. The original
                    # upstream file is not claimed to have been re-verified.
                    old_ep=ep.parent
                    if '--archived-redub' not in sys.argv[3:] or old_ep.parent!=Path(__file__).resolve().parent.parent/'2025-2026':
                        raise FileNotFoundError('原实拍源不可读，不能验证素材')
                    from voice_profile import archived_delivery
                    old_video=archived_delivery(old_ep)
                    oldproof=json.loads((old_ep/'verified.json').read_text('utf-8-sig'))
                    old_selection=old_ep/'实拍选段.json'
                    if not old_video or sha256(old_selection.read_bytes()).hexdigest()!=oldproof.get('footageSelectionSHA256'):
                        raise ValueError('原交付或原选段验收证据不符')
                    old_plan=json.loads((old_ep/'plan.json').read_text('utf-8-sig'))
                    old_delivery=json.loads((old_ep/'delivery.json').read_text('utf-8-sig'))
                    if old_plan!=plan or old_delivery.get('source')!=plan.get('source') or (old_ep/'source-lines.txt').read_bytes()!=(ep/'source-lines.txt').read_bytes():
                        raise ValueError('配音修订与原稿来源、标题、账号或逐句文案不一致')
                    if json.loads((old_ep/'风格断点.json').read_text('utf-8-sig'))!=json.loads((ep/'风格断点.json').read_text('utf-8-sig')):
                        raise ValueError('修订不属于原制片批次与风格断点')
                    old_media=json.loads((old_ep/'素材断点.json').read_text('utf-8-sig'))
                    if len(old_media['clips'])!=len(media['clips']):raise ValueError('修订剪辑数量与原片不一致')
                    for clip in media['clips']:
                        prior=next((x for x in old_media['clips'] if x['asset']==clip['asset'] and x['key']==clip['key'] and x['path']==clip['path'] and x['sourceStart']==clip['sourceStart']),None)
                        if not prior:raise ValueError('新工程剪辑与旧选段记录不一致')
                        original=old_ep/'film/assets'/clip['asset'];copied=ep/'film/assets'/clip['asset']
                        if not original.is_file() or sha256(original.read_bytes()).digest()!=sha256(copied.read_bytes()).digest():raise ValueError('复用剪辑指纹不一致')
                        verify_frames(old_ep,old_video,[prior])
                    report['reusedArchivedClips']={'sourceUnavailable':True,'archivedVideo':str(old_video),'clips':[c['asset'] for c in missing],'method':'旧交付完整哈希、原选段验收及剪辑字节和新旧成片帧对照'}
                for clip in media['clips']:
                    if Path(clip['path']).is_file():
                        st=Path(clip['path']).stat()
                        assert (st.st_size,st.st_mtime_ns)==(clip['sourceSize'],clip['sourceMtime']), '共享库实拍来源已更新，需重新选片'
                report['libraryClipFrames']=verify_frames(ep,video,media['clips'])
                report['libraryShots']+=len(media['clips'])
                report['footageSelectionSHA256']=sha256((ep/'实拍选段.json').read_bytes()).hexdigest()
            for shot in media.get('evidence',[]):
                assert 'assets/'+shot['asset'] in assets
                assert shot['url'].startswith('https://') and shot['label'] in unescape(page)
                assert shot['sha256']==sha256((ep/'film/assets'/shot['asset']).read_bytes()).hexdigest()
            report['evidenceSources']=[s['url'] for s in media.get('evidence',[])]
            if plan.get('publicBrand'):
                visible=re.sub(r'<(style|script)\b[^>]*>.*?</\1>',' ',page,flags=re.I|re.S)
                public=unescape(re.sub(r'<[^>]+>',' ',visible))
                captions=video.with_suffix('.srt').read_text('utf-8-sig')
                brand_editor.check_public_text(plan,public+' '+captions)
                from material import read
                tags=read(Path(__file__).resolve().parent.parent/'2025-2026'/'素材选用.json').get('已看片',{})
                still_keys=brand_editor.reviewed_keys(plan,tags,'reviewedStills')
                clip_keys=brand_editor.reviewed_keys(plan,tags,'reviewedClips')
                images={s['asset'] for s in media['shots'] if s['key'] in still_keys}
                images.update(s['asset'] for group in ('evidence','generated') for s in media.get(group,[])
                              if s.get('brandUse') in ('通用无品牌','万物荟自有'))
                assert all(Path(src).name in images for src in assets),'成片含未复核品牌呈现的图片'
                approved_clips={s['asset'] for s in media.get('clips',[]) if s['key'] in clip_keys}
                if report.get('reusedArchivedClips'):
                    if oldproof.get('publicBrandPolicy')!=plan['publicBrand']['policy'] or oldproof.get('reviewedClipCount')!=len(old_media['clips']):
                        raise ValueError('原成片品牌素材验收记录不匹配')
                    approved_clips.update(report['reusedArchivedClips']['clips'])
                placed=re.findall(r'<video\b[^>]*\bsrc="([^"]+)"',page,re.I)
                assert all(Path(src).name in approved_clips for src in placed),'成片含未复核品牌呈现的实拍'
                report.update(publicBrandPolicy=plan['publicBrand']['policy'],reviewedClipCount=len(placed),
                              reviewedImageCount=len(assets))
if len(sys.argv) > 3 and sys.argv[3] != 'none' and not sys.argv[3].startswith('--'):
    report['motionCanvasFingerprint'] = sys.argv[3]
proof_tmp = ep/'verified.json.tmp'
proof_tmp.write_text(json.dumps(report,ensure_ascii=False,indent=2),'utf8')
proof_tmp.replace(ep/'verified.json')
print(json.dumps({k:v for k,v in report.items() if k not in ['newPicturesSHA256']},ensure_ascii=False),flush=True)
