import unittest
import sqlite3
import tempfile
import hashlib
from pathlib import Path
from unittest.mock import patch, MagicMock
import studio

class DB:
    def execute(self,*args): return self
    def fetchall(self): return [('r',)]

class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.event_db = sqlite3.connect(':memory:')
        self.event_db.row_factory = sqlite3.Row
        self.addCleanup(self.event_db.close)
        writer=patch('writing_model.open_writer'); self.addCleanup(writer.stop); writer.start().return_value.metadata={}
        voice=patch.object(studio,'production_voice',return_value='真真'); self.addCleanup(voice.stop); voice.start()

    def test_vision_close_force_stops_unresponsive_server(self):
        import benchmark_vision, subprocess
        instance=benchmark_vision.Vision(None); proc=MagicMock(); proc.poll.return_value=None
        proc.wait.side_effect=[subprocess.TimeoutExpired('llama',20),0];instance.proc=proc
        instance.close()
        proc.terminate.assert_called_once();proc.kill.assert_called_once();self.assertIsNone(instance.proc)

    def test_silent_reference_keeps_lyrics_out_of_original_text(self):
        ref={'id':'r','rev':1,'title':'参考','source_kind':'silent','cues':[{'text':'背景歌曲'}], 'v2':{'source_text':'参考画面观察：仓库纸箱','variants':[]}}
        with patch.object(studio,'settings',return_value={'rules':{'categories':[]}}), patch.object(studio,'policy_key',return_value='p'), patch.object(studio,'load_ref',return_value=ref):
            row=studio.dispatch(DB(),{'action':'creative-library'},None)['v2_library'][0]
        self.assertEqual((row['source_status'],row['source_text']),('纯画面',''))

    def test_edit_keeps_unverified_source_warning(self):
        row={'id':'v','title_lines':['上','下'],'lines':['正文'],'shots':['画面']}
        ref={'id':'r','rev':1,'title':'参考','duration':10,'v2':{'kind':'spoken','style':'creative','duration':60,'source_text':'待核原文','source_verification':'提取文本待逐字核对','variants':[row]}}
        review={'v':{'level':'pass','ai':{'risk_level':'pass','issues':[]}}}
        with patch.object(studio,'settings',return_value={'rules':{'categories':[]}}), patch.object(studio,'policy_key',return_value='p'), patch.object(studio,'load_ref',return_value=ref), patch.object(studio,'state',side_effect=lambda db,key:{'ref':ref}), patch.object(studio,'save_with_policy'), patch('v2_generation.remap_edit_visuals',return_value=(['画面'],[])), patch('v2_generation.review_v2',return_value=review), patch('v2_generation.audit_attribution'), patch('v2_generation.check_company_ending'), patch('v2_generation.company_ending_issue',return_value=''), patch('v2_generation.recent_voice_rate',return_value=None):
            studio.dispatch(self.event_db,{'action':'v2-edit','id':'r','rev':1,'variant':'v','title_lines':['上','下'],'lines':['正文'],'shots':['画面']},None)
        self.assertEqual(review['v']['level'],'warn')
        self.assertIn('参考来源尚待核对',review['v']['ai']['issues'][0]['reason'])

    def test_effective_review_uses_policy_hash_and_never_hides_block(self):
        ref={'id':'r','rev':1,'title':'参考','v2':{'variants':[{'id':'old','title_lines':['上','下'],'lines':['修改过的文案'],'shots':[],'review':{'level':'pass','policy':'old','text_hash':'old'}},{'id':'blocked','title_lines':['上','下'],'lines':['内容'],'shots':[],'review':{'level':'block','policy':'old','text_hash':'old'}}]}}
        with patch.object(studio,'settings',return_value={'rules':{'categories':[]}}), patch.object(studio,'policy_key',return_value='p'), patch.object(studio,'load_ref',return_value=ref):
            rows=studio.dispatch(DB(),{'action':'creative-library'},None)['v2_library'][0]['variants']
        self.assertEqual([x['effective_review_level'] for x in rows],['需复审','block'])
        self.assertEqual(rows[0]['review']['level'],'pass')

    def test_current_policy_and_text_review_remains_current(self):
        from v2_generation import review_text
        v={'id':'v','title_lines':['上','下'],'lines':['正文'],'shots':['画面']}
        v['review']={'level':'pass','policy':'p','text_hash':hashlib.sha256(review_text(v).encode('utf8')).hexdigest()}
        ref={'id':'r','rev':1,'title':'参考','v2':{'variants':[v]}}
        with patch.object(studio,'settings',return_value={'rules':{'categories':[]}}), patch.object(studio,'policy_key',return_value='p'), patch.object(studio,'load_ref',return_value=ref):
            row=studio.dispatch(DB(),{'action':'creative-library'},None)['v2_library'][0]['variants'][0]
        self.assertEqual(row['effective_review_level'],'pass')

    def test_background_channel_signatures_are_quarantined(self):
        from benchmarks import suspect_transcript
        self.assertTrue(suspect_transcript([{'text':'优优独播剧场'}]))
        self.assertTrue(suspect_transcript([{'text':'MING PAO CANADA'}]))
        self.assertTrue(suspect_transcript([{'text':'鱼肉'},{'text':'请不吝点赞订阅转发打赏支持明镜与点点栏目'}]))

    def test_no_audio_existing_srt_is_available_as_subtitles(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); (root/'captions.srt').write_text('1\n00:00:00,000 --> 00:00:02,000\n实际字幕\n',encoding='utf8')
            ref={'id':'r','rev':1,'title':'参考','path':str(root/'video.mp4'),'duration':3,'audio':False}
            with patch.object(studio,'settings',return_value={'rules':{'categories':[]}}), patch.object(studio,'policy_key',return_value='p'), patch.object(studio,'load_ref',return_value=ref), patch.object(studio,'state',return_value={}), patch.object(studio,'save_ref') as save:
                result=studio.dispatch(DB(),{'action':'creative-extract-source','id':'r','rev':1},None)
            self.assertEqual(result['batch_status'],'extracted_subtitles')
            self.assertEqual(ref['source_kind'],'subtitles')
            self.assertEqual(ref['cues'][0]['text'],'实际字幕')
            save.assert_called_once()

    def test_screen_text_is_not_overwritten(self):
        ref={'id':'r','rev':1,'screen_text':'已有画面文字'}
        with patch.object(studio,'settings',return_value={'rules':{'categories':[]}}), patch.object(studio,'policy_key',return_value='p'), patch.object(studio,'load_ref',return_value=ref):
            with self.assertRaisesRegex(ValueError,'不能直接覆盖'):
                studio.dispatch(DB(),{'action':'creative-save-screen-text','id':'r','rev':1,'kind':'fixed','text':'新文字'},None)

    def test_silent_marker_does_not_replace_text(self):
        ref={'id':'r','rev':1,'cues':[{'text':'已有字幕'}]}
        with patch.object(studio,'settings',return_value={'rules':{'categories':[]}}), patch.object(studio,'policy_key',return_value='p'), patch.object(studio,'load_ref',return_value=ref):
            with self.assertRaisesRegex(ValueError,'已有文字记录'):
                studio.dispatch(DB(),{'action':'creative-mark-silent','id':'r','rev':1},None)

    def test_append_preserves_existing_variants(self):
        ref={'id':'r','rev':2,'duration':20,'title':'测试','v2':{'kind':'spoken','style':'creative','source_text':'原文','variants':[{'id':'old','lines':['原稿'],'title_lines':['旧','稿'],'shots':['旧画面']}]}}
        generated={'stage':'ingredient','stage_reason':'成分','kind':'spoken','style':'creative','source_text':'原文','variants':[{'id':'new','lines':['新稿'],'title_lines':['新','稿'],'shots':['新画面'],'review':{'level':'pass','ai':{'risk_level':'pass','issues':[]}}}]}
        def state(db,key): return {'ref':ref}
        with patch.object(studio,'settings',return_value={'rules':{'categories':[]}}), patch.object(studio,'policy_key',return_value='p'), patch.object(studio,'load_ref',return_value=ref), patch.object(studio,'state',side_effect=state), patch.object(studio,'save_with_policy'), patch('v2_generation.generate',return_value=generated), patch('v2_generation.recent_voice_rate',return_value=None):
            result=studio.dispatch(self.event_db,{'action':'creative-append','id':'r','rev':2,'kind':'spoken','source_text':'原文','count':1,'append_existing':True},None)
        self.assertEqual([x['id'] for x in ref['v2']['variants']],['old','new'])
        self.assertEqual(result['added_variant_ids'],['new'])


    def test_extracted_source_adds_warning_to_generated_draft(self):
        ref={'id':'r','rev':2,'duration':20,'title':'测试','drafts':[]}
        generated={'stage':'ingredient','stage_reason':'成分','kind':'spoken','style':'creative','source_text':'待核实原文','variants':[{'id':'v','lines':['正文'], 'title_lines':['上','下'], 'shots':['画面'], 'review':{'level':'pass','ai':{'risk_level':'pass','issues':[]}}}]}
        with patch.object(studio,'settings',return_value={'rules':{'categories':[]}}), patch.object(studio,'policy_key',return_value='p'), patch.object(studio,'load_ref',return_value=ref), patch.object(studio,'state',return_value={}), patch.object(studio,'save_with_policy'), patch('v2_generation.generate',return_value=generated), patch('v2_generation.recent_voice_rate',return_value=None):
            studio.dispatch(self.event_db,{'action':'v2-generate','id':'r','rev':2,'source_text':'待核实原文','source_unverified':True,'kind':'spoken','count':1},None)
        self.assertEqual(ref['v2']['source_verification'],'参考原文待核')
        self.assertEqual(ref['v2']['variants'][0]['review']['level'],'warn')
        self.assertIn('尚待逐字核对',ref['v2']['variants'][0]['review']['ai']['issues'][0]['reason'])

    def test_library_includes_source_and_variants_without_legacy_drafts(self):
        ref={'id':'r','rev':2,'title':'参考','status':'待分析','cues':[{'text':'原文'}], 'drafts':[{'old':'draft'}], 'v2':{'kind':'spoken','variants':[{'id':'v'}]}}
        with patch.object(studio,'settings',return_value={'rules':{'categories':[]}}), patch.object(studio,'policy_key',return_value='p'), patch.object(studio,'load_ref',return_value=ref), patch('benchmarks.suspect_transcript',return_value=''):
            row=studio.dispatch(DB(),{'action':'creative-library'},None)['v2_library'][0]
        self.assertEqual((row['source_text'],row['source_status'],row['kind']),('原文','已提供','spoken'))
        self.assertEqual(row['variants'][0]['id'],'v')
        self.assertNotIn('history',row)
    def test_append_skips_existing_and_rejects_stale_or_unchecked_source(self):
        ref={'id':'r','rev':2,'v2':{'variants':[{'id':'old'}]}}
        with patch.object(studio,'settings',return_value={'rules':{'categories':[]}}), patch.object(studio,'policy_key',return_value='p'), patch.object(studio,'load_ref',return_value=ref), patch.object(studio,'state',return_value={'ref':ref}):
            self.assertEqual(studio.dispatch(self.event_db,{'action':'creative-append','id':'r','rev':2},None)['batch_status'],'skipped_existing')
            with self.assertRaisesRegex(ValueError,'内容已更新'): studio.dispatch(self.event_db,{'action':'creative-append','id':'r','rev':1},None)
            ref['v2']={}; ref['cues']=[{'text':'重复'}]; ref['transcript_source']='疑似识别幻觉，待核实'
            with self.assertRaisesRegex(ValueError,'疑似识别幻觉'): studio.dispatch(self.event_db,{'action':'creative-append','id':'r','rev':2,'kind':'spoken'},None)

if __name__=='__main__': unittest.main()
