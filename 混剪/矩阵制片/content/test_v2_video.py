"""Focused v2 framing regression with a generated, disposable local clip."""
import sqlite3
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from contextlib import closing
from unittest.mock import patch

import v2_video
import studio
import v2_batches
from v2_generation import review_text
from benchmarks import probe
from render import run
from store import BIN, connect


class V2FramingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name)
        with patch('store.DATA', cls.root / 'content-data'):
            connect().close()
        cls.clip = cls.root / 'fixture.mp4'
        run([BIN / 'ffmpeg.exe', '-v', 'error', '-f', 'lavfi', '-i',
             'testsrc2=size=320x240:rate=30:duration=2', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', cls.clip])
        cls.item = {'id': 'fixture', 'file': str(cls.clip), 'sha': hashlib.sha256(cls.clip.read_bytes()).hexdigest(), 'start': 0.0,
                    'end': 2.0, 'text': 'fixture'}

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def setUp(self):
        data_root = patch.object(v2_video, 'DATA', self.root / 'content-data')
        data_root.start()
        self.addCleanup(data_root.stop)
        rotation_data = patch.object(v2_batches, 'DATA', self.root / 'content-data')
        rotation_data.start()
        self.addCleanup(rotation_data.stop)
        self.db = sqlite3.connect(':memory:')
        self.db.execute('CREATE TABLE refs(id TEXT)')
        inventory = patch('visual_index.refresh_assets', return_value={})
        inventory.start()
        self.addCleanup(inventory.stop)
        self.catalog = patch.object(v2_video, 'catalog', return_value={'fixture': self.item})
        self.catalog.start()
        library = patch('visual_index.is_library_footage', side_effect=lambda path, kind: Path(path).resolve()==self.clip.resolve() and kind=='owned')
        library.start()
        self.addCleanup(library.stop)

    def tearDown(self):
        self.catalog.stop()
        self.db.close()

    def render(self, **shot):
        spec = {'file': str(self.clip), 'source_start': 0, 'duration': 1.0, **shot}
        return v2_video.render_variant(self.db, {'v2': {'kind': 'fixed', 'duration': 1}}, {},
            {'title_lines': ['第一行', '第二行'], 'shots': [spec]}, self.root)

    def test_contain_and_default_are_rendered(self):
        for kwargs in ({'crop': [30, 0, 240, 200], 'fit': 'contain'}, {}):
            result = self.render(**kwargs)
            seconds, streams = probe(result['file'])
            self.assertEqual(result['engine'], 'WHFactory')
            self.assertAlmostEqual(seconds, 1, delta=.05)
            self.assertIn('video', streams)
            self.assertNotIn('audio', streams)
            self.assertIn('第一行－第二行', Path(result['file']).name)

    def test_actual_factory_manifest_keeps_per_shot_label(self):
        result=self.render(label='本厂现场示意')
        manifest=json.loads(Path(result['factory_manifest']).read_text('utf-8-sig'))
        self.assertEqual(manifest['shots'][0]['label'],'本厂现场示意')

    def test_crop_boundaries_and_types_rejected(self):
        for crop in ([100, 0, 240, 200], [-1, 0, 10, 10], [0, 0, 10.0, 10], [0, 0, 0, 10]):
            with self.subTest(crop=crop), self.assertRaises(ValueError):
                self.render(crop=crop, fit='contain')
        with self.assertRaises(ValueError):
            self.render(fit='invalid')

    def test_render_readback_uses_reference_id_after_passing_crop(self):
        variant = {'id': '稿件', 'title_lines': ['标题', '副题'], 'lines': [], 'shots': ['车间'],
                   'shot_files': [{'file': str(self.clip), 'crop': [30, 0, 240, 200], 'fit': 'contain'}]}
        digest = hashlib.sha256(review_text(variant).encode()).hexdigest()
        variant['review'] = {'level': 'pass', 'policy': 'policy', 'text_hash': digest}
        ref = {'id': '原片', 'rev': 1, 'duration': 1, 'drafts': [],
               'v2': {'kind': 'fixed', 'duration': 1, 'variants': [variant]}}
        with (closing(sqlite3.connect(':memory:')) as db,
              patch.object(studio, 'settings', return_value={'rules': {'categories': []}}),
              patch.object(studio, 'policy_key', return_value='policy'),
              patch.object(studio, 'load_ref', return_value=ref),
              patch.object(studio, 'save_with_policy'),
              patch.object(v2_batches, 'check_review'),
              patch.object(v2_batches, 'production_voice', return_value='真真'),
              patch.object(studio, 'state', side_effect=lambda _, key: {'id': key}),
              patch.object(v2_video, 'render_variant', return_value={'file': str(self.clip), 'seconds': 1}) as renderer):
            result = studio.dispatch(db, {'action':'v2-render', 'id':'原片', 'rev':1, 'variant':'稿件'}, None)
        self.assertEqual(renderer.call_args.args[3]['shots'][0]['crop'], [30, 0, 240, 200])
        self.assertEqual(result['id'], '原片')
        self.assertEqual(result['render_result'], variant['last_render'])

    def test_single_render_conflict_cleans_matching_srt(self):
        import studio, v2_batches, store
        with tempfile.TemporaryDirectory() as d:
            output=Path(d)/'film.mp4'; output.write_bytes(b'film')
            subtitle=output.with_suffix('.srt'); subtitle.write_text('subtitle', encoding='utf8')
            result={'file':str(output),'subtitle_file':str(subtitle),'subtitle_sha256':store.sha(subtitle)}
            variant={'id':'draft'}; ref={'id':'r','rev':1,'v2':{'kind':'fixed','variants':[variant]}}
            with (patch.object(studio,'settings',return_value={'rules':{'categories':[]}}),
                  patch.object(studio,'policy_key',return_value='policy'),
                  patch.object(studio,'load_ref',return_value=ref),
                  patch.object(studio,'save_with_policy',side_effect=ValueError('approval changed')),
                  patch.object(v2_batches,'script_hash',return_value='hash'),
                  patch.object(v2_batches,'render_one',return_value=result)):
                with self.assertRaisesRegex(ValueError,'approval changed'):
                    studio.dispatch(None, {'action':'v2-render','id':'r','rev':1,'variant':'draft'}, None)
            self.assertFalse(output.exists()); self.assertFalse(subtitle.exists())

    def test_missing_footage_is_not_guessed(self):
        with self.assertRaisesRegex(ValueError, '本地已核画面不足'):
            v2_video._local_pick({'description': '装车'}, {}, 1, lambda *args: True, '')

    def test_static_source_is_rejected_before_render(self):
        freeze = self.root/'static.mp4'
        run([BIN/'ffmpeg.exe','-y','-v','error','-f','lavfi','-i','color=blue:size=320x240:rate=30:duration=2',
             '-c:v','libx264',freeze])
        self.assertFalse(v2_video._source_has_motion({**self.item,'file':str(freeze)},0,2))
        self.assertTrue(v2_video._source_has_motion(self.item,0,2))

    def test_spoken_keeps_only_the_automatically_checked_catalog(self):
        import store
        from contextlib import nullcontext
        self.db.execute('CREATE TABLE settings(id INTEGER PRIMARY KEY, data TEXT)')
        self.db.execute('INSERT INTO settings VALUES(1,?)', ('{"voices":["真真"]}',))
        with (patch('visual_index.local_visual_catalog', return_value={}) as local,
              patch.object(v2_video, 'Speech', return_value=nullcontext()),
              patch('voice_timeline.record_sentences', return_value=[('核对营养表。',None,0,4)]),
              patch.object(v2_video, '_pick') as manual):
            with self.assertRaisesRegex(ValueError,'条包粉剂或条形小袋包装实拍'):
                v2_video.render_variant(self.db,{'v2':{'kind':'spoken','style':'creative'}},{},
                    {'title_lines':['标题','副题'],'lines':['核对营养表。'],'shots':[{'file':str(self.clip)}]},self.root)
        local.assert_called_once()
        manual.assert_not_called()

    def test_long_subtitles_follow_speech_and_remain_single_line(self):
        line = '先把现有产品的规格写清楚，再确认想沿用的包装和下一份样品。'
        short = '请留一份样品。'
        screens = v2_video._subtitle_screens([(line, None, .3, 5.2), (short, None, 5.2, 7.1)])
        self.assertEqual(''.join(''.join(s['text'].split()) for s in screens), ''.join(v2_video.display_caption(line + short).split()))
        self.assertEqual(screens[0]['start'], .3)
        self.assertEqual(screens[-1], {'text': v2_video.display_caption(short), 'start': 5.2, 'end': 7.1})
        self.assertTrue(all(0 < len(s['text']) <= 22 and r'\N' not in s['text'] for s in screens))
        self.assertTrue(all(a['end'] == b['start'] for a,b in zip(screens, screens[1:])))

    def test_display_caption_numbers_names_ranges_and_srt(self):
        from caption_display import display_caption, format_srt
        cases = [('5%–10%', '5%–10%'), ('2.5 ～ 3.5', '2.5 ～ 3.5'),
                 ('３－５', '３－５'), ('B-12、5-HTP', 'B-12 5-HTP'),
                 ('甲——乙', '甲 乙'), ('ab—3', 'ab 3'), ('5%（浓度）', '5% 浓度'),
                 ('L-carnitine', 'L-carnitine'), ('α-GPC', 'α-GPC'),
                 ('L-肉碱', 'L-肉碱'), ('10—工厂', '10 工厂')]
        for source, expected in cases:
            self.assertEqual(display_caption(source), expected)
            self.assertEqual(display_caption(expected), expected)
        self.assertEqual(format_srt([{'text':'甲，乙！','first':0,'last':50}]),
                         '1\n00:00:00,000 --> 00:00:02,000\n甲 乙\n\n')

    def test_protected_symbols_survive_original_cross_screen_breaks(self):
        from caption_display import display_caption, display_captions, format_srt
        for word, prefix in [('B-12', 14), ('3.5%', 11), ('5-HTP', 14), ('4\u20136', 14)]:
            text='\u7532'*prefix + word + '\u4e59'*14
            screens=v2_video._subtitle_screens([(text,None,0,10)])
            parts=[row['text'] for row in screens]
            self.assertEqual(''.join(parts), display_caption(text))
            self.assertEqual(display_captions(parts), parts)
            self.assertEqual((screens[0]['start'],screens[-1]['end']), (0,10))
            rows=[{'text':row['text'],'first':round(row['start']*25),'last':round(row['end']*25)} for row in screens]
            output=format_srt(rows)
            self.assertTrue(all(row['text'] in output for row in screens))

    def test_too_short_exact_match_does_not_hide_usable_match(self):
        items = {
            'short': {**self.item, 'id': 'short', 'positive_description': '玻璃瓶灌装贴标', 'end': .6, 'source_kind':'owned', 'visual_frames':[{}, {}, {}]},
            'long': {**self.item, 'id': 'long', 'positive_description': '棕色玻璃瓶灌装贴标', 'end': 6.0, 'source_kind':'owned', 'visual_frames':[{}, {}, {}]},
        }
        selected, start = v2_video._local_pick({'description': '玻璃瓶灌装贴标'}, items, 5.0, lambda *a:True, '')
        self.assertEqual((selected['id'], start), ('long', 0.0))
        with self.assertRaisesRegex(ValueError, '本地已核画面不足'):
            v2_video._local_pick({'description': '玻璃瓶灌装贴标'}, items, 10.0, lambda *a:True, '')

    def test_nutrition_table_is_illustrated_with_packaging(self):
        spec = {'line': '一条粉撕开就能冲 可营养表上的一份'}
        clip = {**self.item, 'id':'example', 'source_kind':'owned', 'visual_frames':[{}, {}, {}]}
        for description, forms in (('条包机封口工序', ['粉剂']), ('瓶子经过贴标机', ['粉剂'])):
            with self.subTest(description=description):
                chosen, _ = v2_video._local_pick(spec, {'example':{**clip,
                    'positive_description':description, 'dosage_tags':forms}}, 2, lambda *args:True, '粉剂')
                self.assertEqual(chosen['id'], 'example')
        with self.assertRaisesRegex(ValueError, '缺少条包粉剂'):
            v2_video._local_pick(spec, {'example':{**clip, 'positive_description':'营养表表头每份'}},
                                 2, lambda *args:True, '粉剂')
        self.assertEqual(v2_video._missing_terms(spec, '粉剂'),
                         ['益生菌条包生产车间', '固体饮料条包 生产线', '保健品条包包装', '粉剂条包机'])

    def test_short_descriptive_filename_matches_but_generic_one_does_not(self):
        for name, usable in [('混料', True), ('设备', False)]:
            with self.subTest(name=name):
                item = {**self.item, 'file': name + '.mp4', 'text': name, 'positive_description': '画面中的混料' if usable else '', 'source_kind':'owned','visual_frames':[{}, {}, {}]}
                if usable:
                    selected, _ = v2_video._local_pick({'description': name + '特写'}, {'clip': item}, 2.0, lambda *a:True, '')
                    self.assertEqual(selected['id'], item['id'])
                else:
                    with self.assertRaisesRegex(ValueError, '本地已核画面不足'):
                        v2_video._local_pick({'description': name + '特写'}, {'clip': item}, 2.0, lambda *a:True, '')

    def test_generic_and_external_proof_are_not_guessed(self):
        external = {**self.item, 'file': '网络素材（抖音）/shot_01.mp4', 'positive_description':'胶囊灌装', 'source_kind':'external','visual_frames':[{}, {}, {}]}
        with patch.object(v2_video,'eligible_factory_sha',return_value=True):
            with self.assertRaisesRegex(ValueError, '本地已核画面不足'):
                v2_video._local_pick({'line':'万物荟工厂生产资质','_own_required':True}, {'x': external}, 1, lambda *a:True, '胶囊')
            with self.assertRaisesRegex(ValueError, '本地已核画面不足'):
                v2_video._local_pick({'description':'纸盒开合'}, {'x': {**external, 'positive_description':'纸盒堆放'}}, 1, lambda *a:True, '')

    def test_long_direction_keeps_specific_process_and_requires_other_actions(self):
        item = {**self.item, 'file': '混料.mp4', 'positive_description':'混料操作', 'source_kind':'owned','visual_frames':[{}, {}, {}]}
        selected, _ = v2_video._local_pick({'description': '工厂自有添加原材料与混料的现场实拍'}, {'x': item}, 1, lambda *a:True, '')
        self.assertEqual(selected['id'], item['id'])
        for detail in ('混料机里搅拌', '混料机内搅拌', '工人把物料投入混料机，切到叶片搅拌的近景'):
            with self.subTest(detail=detail), self.assertRaisesRegex(ValueError, '本地已核画面不足'):
                v2_video._local_pick({'description': detail}, {'x': item}, 1, lambda *a:True, '')
        selected, _ = v2_video._local_pick({'description': '混料机现场'}, {'x': item}, 1, lambda *a:True, '')
        self.assertEqual(selected['id'], item['id'])
        with self.assertRaisesRegex(ValueError, '本地已核画面不足'):
            v2_video._local_pick({'description': '在红色纸盒内安装温度记录探头'},
                           {'x': {**item, 'positive_description': '红色纸盒'}}, 1, lambda *a:True, '')

    def test_same_long_source_can_supply_distinct_intervals(self):
        item={**self.item,'id':'long','sha':'long','positive_description':'硬胶囊制作','end':30.0,'source_kind':'owned','visual_frames':[{}, {}, {}]}
        used=[{'sha':'long','start':0.0,'source_duration':5.0}]
        selected,start=v2_video._local_pick({'description':'硬胶囊制作'}, {'long':item},5.0,lambda x,start,length: start>=5.0,'')
        self.assertEqual(selected['id'],'long'); self.assertGreaterEqual(start,5.0)
        self.assertLessEqual(start+5.0,30.0)

    def test_specific_match_beats_unused_loose_match(self):
        items = {'a': {**self.item, 'id': 'a', 'sha': 'a', 'positive_description': '玻璃瓶灌装', 'source_kind':'owned','visual_frames':[{}, {}, {}]},
                 'b': {**self.item, 'id': 'b', 'sha': 'b', 'positive_description': '灌装', 'source_kind':'owned','visual_frames':[{}, {}, {}]}}
        # The precise shot is already used; the loose shot does not prove a
        # glass bottle. Do not guess or reuse it within the same film.
        with self.assertRaisesRegex(ValueError, '本地已核画面不足'):
            v2_video._local_pick({'description': '玻璃瓶灌装'}, items, 1, lambda item,*a:item['id']!='a', '')

    def test_split_library_uses_visual_not_folder_and_caches_new_analysis(self):
        import network_shots
        root = self.root / 'split-library'
        folder = root / '混料参考' / '作者_123'
        folder.mkdir(parents=True, exist_ok=True)
        a, b = folder / 'shot_01.mp4', folder / 'shot_02.mp4'
        import shutil
        shutil.copyfile(self.clip, a)
        run([BIN / 'ffmpeg.exe', '-v', 'error', '-f', 'lavfi', '-i',
             'color=red:size=320x240:rate=30:duration=2', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', b])
        (self.root / '食品生产素材内容核查.json').write_text(json.dumps({'items': [
            {'sha256': hashlib.sha256(f.read_bytes()).hexdigest(), 'reviewed': True,
             'dosage_tags': ['粉剂'], 'stage_tags': ['原料处理'],
             'description': '食品工厂已核实画面'} for f in (a, b)]}, ensure_ascii=False), encoding='utf-8')
        (folder / '来源.json').write_text(json.dumps({'标题': '粉料混合', '原片': str(self.clip), '镜头': [
            {'file': a.name, 'start': 0, 'end': 2, 'visual': '叉车搬运托盘'},
            None, {'file': str(self.clip), 'start': 0, 'end': 2, 'visual': '粉料混合'},
            {'file': b.name, 'start': 'bad', 'end': 4},
            {'file': b.name, 'start': 2, 'end': 4}]}, ensure_ascii=False), encoding='utf-8')
        class FakeModel:
            calls = 0
            def caption_shots(self, ref, shots):
                FakeModel.calls += 1
                return ['粉料混合近景']
            def close(self): pass
        with patch.object(network_shots, 'ROOT', root), patch.object(network_shots, 'DATA', self.root), \
             patch.object(v2_video, 'eligible_factory_sha', return_value=True):
            found, _ = network_shots.discover(self.db, '粉料混合', FakeModel)
            self.assertEqual(len(found), 2)
            verified={x['id']:{**x,'source_kind':'external','visual_frames':[{}, {}, {}], 'positive_description':x['text']} for x in found}
            chosen, _ = v2_video._local_pick({'description': '粉料混合'}, verified, 1, lambda *a:True, '')
            self.assertEqual(Path(chosen['file']), b)
            network_shots.discover(self.db, '粉料混合', FakeModel)
            self.assertEqual(FakeModel.calls, 1)
            with patch('visual_index.local_visual_catalog', return_value=verified), \
                 patch.object(v2_video, '_factory_render', side_effect=lambda folder,tmp,titles,focus,lines,cues,shots,*args,**kwargs: {'shots':shots}):
                result = v2_video.render_variant(self.db, {'v2': {'kind': 'fixed', 'duration': 1}}, {},
                    {'title_lines': ['工艺实拍', '产品制作'], 'shots': [{'description': '粉料混合', 'duration': 1}]}, self.root)
            self.assertEqual(Path(result['shots'][0]['file']), b)

    def test_visual_confirmation_uses_one_prompt_and_checks_three_frames(self):
        import network_shots, threading
        from factory_product_scope import FRAME_QUESTION
        lock = threading.Lock()
        class FakeModel:
            calls = []
            def caption_shots(self, ref, shots):
                with lock: self.calls.append((ref['question'], shots, ref.get('scale')))
                if shots[0]['frame_time'] < .2:
                    return ['类型=生产车间实拍｜动作=设备静止没人动｜形态=看不出｜液体=没有｜描述=空镜头']
                return ['类型=生产车间实拍｜动作=装盒装箱｜形态=硬胶囊｜液体=没有｜描述=硬胶囊经过装盒机，纸盒依次打开']
            def close(self): pass
        item = {**self.item, 'text': '桌上的纸盒'}
        with patch.object(network_shots, 'DATA', self.root):
            first=network_shots.verify_visual('纸盒开合', [item], 1, FakeModel)
            self.assertEqual(first[0]['id'], item['id']);self.assertEqual(len(first[0]['visual_evidence']['answers']),3)
            self.assertEqual(first[0]['stage_tags'], ['设备操作', '包装']);self.assertEqual(first[0]['dosage_tags'], ['硬胶囊'])
            self.assertEqual(network_shots.verify_visual('纸盒开合', [item], 1, FakeModel), first)
            self.assertEqual(network_shots.verify_visual('食品厂包装', [item], 1, FakeModel), first)
        frames = network_shots.frame_times(item['start'], item['end'])
        self.assertEqual(len(FakeModel.calls), len(frames))  # one request per frame, then cached
        self.assertTrue(all(call[0] == FRAME_QUESTION and len(call[1]) == 1 and call[2] == 768 for call in FakeModel.calls))
        self.assertNotIn('纸盒开合', FakeModel.calls[0][0])
        self.assertEqual(item['text'], '桌上的纸盒')

    def test_indexed_new_clip_and_owned_render_through_real_catalog(self):
        from matching import catalog
        new_clip = self.root / '网络素材（抖音）' / 'shot_01.mp4'
        new_clip.parent.mkdir(exist_ok=True)
        run([BIN / 'ffmpeg.exe', '-v', 'error', '-f', 'lavfi', '-i',
             'color=blue:size=320x240:rate=30:duration=2', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', new_clip])
        index = self.root / 'index.json'
        index.write_text(json.dumps({'media': [
            {'kind': 'video', 'relative': '万物荟工厂/混料.mp4', 'path': str(self.clip), 'duration': 2},
            {'kind': 'video', 'relative': '网络素材（抖音）/shot_01.mp4', 'path': str(new_clip), 'duration': 2, 'description': '胶囊灌装近景'},
        ]}, ensure_ascii=False), encoding='utf-8')
        self.db.execute('CREATE TABLE owned(sha TEXT, bucket TEXT, path TEXT, duration REAL, hint TEXT)')
        self.db.execute('CREATE TABLE hash_cache(path TEXT, size INTEGER, stamp INTEGER, sha TEXT, PRIMARY KEY(path,size,stamp))')
        observed={
            'own':{**self.item,'source_kind':'owned','visual_frames':[{}, {}, {}],'positive_description':'混料操作'},
            'net':{**self.item,'id':'net','file':str(new_clip),'sha':hashlib.sha256(new_clip.read_bytes()).hexdigest(),
                   'source_kind':'external','visual_frames':[{}, {}, {}],'positive_description':'胶囊灌装近景'}}
        with patch.dict(os.environ, {'MIXCUT_CONTENT_INDEX': str(index), 'MIXCUT_CONTENT_NATIVE_DB': str(self.root / 'none.db')}), patch.object(v2_video, 'catalog', catalog), patch.object(v2_video, 'eligible_factory_sha', return_value=True), patch('visual_index.local_visual_catalog',return_value=observed):
            result = v2_video.render_variant(self.db, {'v2': {'kind': 'fixed', 'duration': 2}}, {},
                {'title_lines': ['工艺实拍', '产品制作'], 'shots': [{'description': '混料', 'duration': 1},
                    {'description': '胶囊灌装', 'duration': 1}]}, self.root)
            self.assertEqual([Path(s['file']) for s in result['shots']], [self.clip, new_clip])
            self.assertIn('video', probe(result['file'])[1])


if __name__ == '__main__':
    unittest.main()
