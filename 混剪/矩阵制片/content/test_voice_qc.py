import unittest
from voice_qc import check_audio, RATE

class VoiceQC(unittest.TestCase):
    def test_registry_version_and_evidence_fail_closed(self):
        import hashlib, json, tempfile
        from pathlib import Path
        from contextlib import ExitStack
        from unittest.mock import patch
        import render
        from voice_timeline import reviewed_recording
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'voices').mkdir();(root/'models').mkdir()
            voice=root/'voices'/'new.gguf';voice.write_bytes(b'new voice')
            model=root/'models'/'base.gguf';model.write_bytes(b'base')
            digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
            spec={'version':'v2','engine':'cosyvoice-cli','voice_file':'voices/new.gguf','voice_sha256':digest(voice),
                  'base_model':'models/base.gguf','base_model_sha256':digest(model),'tempo':1.1}
            registry=root/'voices'/'音色登记.json';registry.write_text(json.dumps({'真真':spec},ensure_ascii=False),encoding='utf8')
            with patch.object(render,'FACTORY',root):
                with ExitStack() as stack: identity=render.Speech(stack).voice_identity('真真')
                ev=root/'proof.json';ev.write_text(json.dumps({'voice':'真真','voice_identity':identity,'sentences':[{'text':'测试'}]},ensure_ascii=False),encoding='utf8')
                film={'voice':'真真','voice_identity':identity,'voice_evidence':str(ev),'voice_evidence_sha256':digest(ev)}
                self.assertEqual(render.require_current_voice(film),identity)
                import inbox_copy, v2_batches, publish_text
                media=root/'film.mp4';media.write_bytes(b'film');film['sha256']=digest(media)
                film['quality_check']={'passed':True,'sha256':film['sha256']}
                sidecar={'schema':1,'channel':'factory','source_id':'content:batch:0','approval_id':'a',
                         'video_sha256':film['sha256'],'publish_text':{'sha256':'copy'}}
                media.with_name(media.name+'.publish.json').write_text(json.dumps(sidecar),encoding='utf8')
                item={'film':film,'approval_id':'a'};variant={'publish_text':{'sha256':'copy'},'title_lines':['题'],'lines':['稿']}
                with patch.object(inbox_copy,'settings',return_value={}),patch.object(inbox_copy,'require_active_approval'), \
                     patch('store.require_enabled_voice'),patch.object(v2_batches,'current_film_qc',return_value=True), \
                     patch.object(v2_batches,'load_batch',return_value={'items':[item]}), \
                     patch.object(v2_batches,'approved',return_value=(None,variant,{'id':'a'})), \
                     patch.object(publish_text,'validate'):
                    inbox_copy.prepare(None,media,film['sha256'],'factory',check_only=True)
                    registry.write_text(json.dumps({'真真':dict(spec,version='v3')},ensure_ascii=False),encoding='utf8')
                    with self.assertRaisesRegex(ValueError,'需重做'):
                        inbox_copy.prepare(None,media,film['sha256'],'factory',check_only=True)
                    registry.write_text(json.dumps({'真真':spec},ensure_ascii=False),encoding='utf8')
                cached=root/'cached.wav';cached.write_bytes(b'cached audio')
                cachemeta={'voice':'真真','text':'测试','identity':identity,'seed':42,'sha256':digest(cached)}
                cached.with_suffix('.source.json').write_text(json.dumps(cachemeta,ensure_ascii=False),encoding='utf8')
                self.assertTrue(render.valid_voice_cache(cached,'真真','测试',identity))
                self.assertFalse(render.valid_voice_cache(cached,'真真','测试',dict(identity,version='v3')))
                cachemeta.pop('identity');cached.with_suffix('.source.json').write_text(json.dumps(cachemeta,ensure_ascii=False),encoding='utf8')
                self.assertFalse(render.valid_voice_cache(cached,'真真','测试',identity))
                old=root/'old.json';old.write_text(json.dumps([{'voice':'真真','text':'测试','file':'old.wav','sha256':'x'}],ensure_ascii=False),encoding='utf8')
                self.assertIsNone(reviewed_recording(old,'真真','测试',identity))
                changed=dict(spec,version='v3');registry.write_text(json.dumps({'真真':changed},ensure_ascii=False),encoding='utf8')
                with self.assertRaisesRegex(ValueError,'需重做'):render.require_current_voice(film)
                registry.write_text(json.dumps({'真真':spec},ensure_ascii=False),encoding='utf8')
                ev.write_text('{}',encoding='utf8')
                with self.assertRaisesRegex(ValueError,'指纹不符'):render.require_current_voice(film)
                registry.write_text(json.dumps({'真真':{'version':'old','engine':'voicestudio','profile':'legacy','tempo':1.1}},ensure_ascii=False),encoding='utf8')
                with ExitStack() as stack:
                    with self.assertRaisesRegex(ValueError,'需更新'):render.Speech(stack).voice_identity('真真')
    def test_homophones_and_missing_character(self):
        audio = b"\x00\x20" * (RATE*9//10) + b"\0\0" * (RATE//10)
        result = {"tokens": ["万", "物", "汇"], "timestamps": [.1, .3, .5]}
        self.assertEqual(check_audio(audio, "万物荟。", result), [])
        self.assertIn("识别文字不符", check_audio(audio, "万物荟工厂。", result)[0])

    def test_independent_asr_only_confirms_neutral_de_on_same_audio(self):
        import hashlib
        from voice_qc import ambiguous_de
        text='老店卖得好。';heard='老店卖的好'
        data=b'\x00\x20'*(RATE*9//10)+b'\0\0'*(RATE//10)
        result={'tokens':list(heard),'timestamps':[.1,.2,.3,.4,.5]}
        confirmation={'model':'whisper.cpp ggml-large-v3-turbo','text':'老店卖得好','pcm_sha256':hashlib.sha256(data).hexdigest()}
        self.assertTrue(ambiguous_de(text,result))
        self.assertEqual(check_audio(data,text,result,independent_asr=confirmation),[])
        self.assertEqual(check_audio(data,text,result,independent_asr=dict(confirmation,pcm_sha256='wrong')),[])
        self.assertEqual(check_audio(data,text,result,independent_asr=dict(confirmation,text='老店卖的好')),[])
        mismatch={'tokens':list('给你'),'timestamps':[.1,.2]}
        forged={'model':confirmation['model'],'text':'跟你','pcm_sha256':confirmation['pcm_sha256']}
        self.assertFalse(ambiguous_de('跟你',mismatch))
        self.assertEqual(check_audio(data,'跟你',mismatch,independent_asr=forged),[])

    def test_silence_inside_word_and_at_punctuation(self):
        tone = b"\x00\x20" * (RATE//4)
        audio = tone + b"\0\0" * (RATE//2) + tone + b"\0\0" * (RATE//10)
        result = {"tokens": ["工", "厂"], "timestamps": [.1, .8]}
        self.assertTrue(any("停顿" in x for x in check_audio(audio, "工厂", result)))
        self.assertEqual(check_audio(audio, "工，厂", result), [])

    def test_failed_recognizer_and_abrupt_end_fail_closed(self):
        audio = b"\x00\x20" * RATE
        self.assertTrue(check_audio(audio, "厂", None))
        self.assertTrue(any("截尾" in x for x in check_audio(audio, "厂", {"tokens": ["厂"], "timestamps": [.2]})))

    def test_retry_and_failure_report(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        import voice_timeline as timeline
        class Speech:
            def __init__(self): self.calls = []
            def voice_identity(self, voice): return {}
            def record(self, voice, text, *, seed, fresh):
                self.calls.append(seed)
                return wav
        with tempfile.TemporaryDirectory() as folder:
            wav = Path(folder) / "voice.wav"
            timeline.write(wav, b"\0\0" * RATE)
            speech = Speech()
            with patch.object(timeline, "sense_timestamps", return_value=None):
                with self.assertRaisesRegex(ValueError, "第1句.*种子45"):
                    timeline.record_sentences(speech, "x", ["工厂。"], folder)
            self.assertEqual(speech.calls, [42,43,44,45])

    def test_approved_brand_only_with_matching_identity(self):
        import hashlib, tempfile
        from pathlib import Path
        from unittest.mock import patch
        import voice_timeline as timeline
        from render import Speech, load_voice_registry
        from contextlib import ExitStack
        registry = load_voice_registry()
        with ExitStack() as stack:
            identity = Speech(stack).voice_identity('杨平')
        entry = registry['杨平']['calibration']['approved_sentence']
        real = timeline.approved_brand_sentence('杨平', entry['text'], identity)
        self.assertIsNone(real)  # 历史句未绑定完整版本身份，不能重新用于新版制作
        with tempfile.TemporaryDirectory() as folder:
            sample=Path(folder)/'approved.wav'; sample.write_bytes(b'approved')
            calibration={'identity':{'version':'v2','engine':'cosyvoice-cli','voice_sha256':'test','base_model_sha256':'base','tempo':1.0},
                'brand_timing_max_seconds':.21,'approved_sentence':{'text':'测试句。','file':'approved.wav','sha256':hashlib.sha256(b'approved').hexdigest()}}
            mocked={'杨平':{'calibration':calibration}}; ident=calibration['identity']
            with patch.object(timeline,'load_voice_registry',return_value=mocked), patch.object(timeline,'FACTORY',Path(folder)):
                self.assertEqual(timeline.approved_brand_sentence('杨平','测试句。',ident),sample)
                self.assertIsNone(timeline.approved_brand_sentence('杨平','测试句。',dict(ident,voice_sha256='changed')))
                self.assertIsNone(timeline.approved_brand_sentence('杨平','测试句。',dict(ident,tempo=1.1)))
                sample.write_bytes(b'changed')
                with self.assertRaises(ValueError): timeline.approved_brand_sentence('杨平','测试句。',ident)

    def test_new_model_brand_timing(self):
        import voice_timeline as timeline
        from unittest.mock import patch
        identity={'engine':'cosyvoice-cli','voice_sha256':'test','base_model_sha256':'base','tempo':1.0}
        calibration={'identity':identity,'brand_timing_max_seconds':.21}
        tokens=list('香港万物汇保健食品工厂')
        times=[0,.12,.24,.36,.54,.72,.84,.96,1.08,1.2,1.32]
        result={'tokens':tokens,'timestamps':times}
        with patch.object(timeline,'load_voice_registry',return_value={'杨平':{'calibration':calibration}}):
            self.assertEqual(timeline.brand_timing_defects(timeline.BRAND,result,identity),[])
            result['timestamps'][4]=.60
            self.assertTrue(timeline.brand_timing_defects(timeline.BRAND,result,identity))
            self.assertEqual(timeline.brand_timing_defects(timeline.BRAND,result,{}),[])

if __name__ == "__main__": unittest.main()
