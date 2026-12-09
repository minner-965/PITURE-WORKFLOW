import unittest
import tempfile
import json
from pathlib import Path
from unittest.mock import patch
import music_intake


class MusicSearchTests(unittest.TestCase):
    @patch('material_search.search_material')
    def test_search_results_are_only_unverified_leads(self, search):
        search.return_value = {'items': [{'id': '123', 'url': 'https://www.douyin.com/video/123'}], 'error': None}
        result = music_intake.search_music('纯音乐')
        search.assert_called_once_with('纯音乐', '抖音')
        self.assertEqual(result[0]['status'], '待核实完整曲目及授权')

    @patch('material_search.search_material')
    def test_verification_is_reported_without_retry(self, search):
        search.return_value = {'items': [], 'error': '抖音需要人工验证'}
        with self.assertRaisesRegex(ValueError, '人工验证'):
            music_intake.search_music('纯音乐')
        self.assertEqual(search.call_count, 1)

    def test_evidenced_original_is_downloaded_and_approved(self):
        candidate = {'title':'Track', 'author':'Composer', 'source_url':'https://douyin.com/video/123',
                     'audio_url':'https://cdn.example.test/full.m4a', 'track_id':'456',
                     'rights_url':'https://example.test/license', 'asset_kind':'complete_original_track',
                     'commercial_use':True, 'duration_seconds':60}
        def copy(addr, path, referer): path.write_bytes(b'fixture audio')
        with tempfile.TemporaryDirectory() as tmp, patch.object(music_intake, 'LIBRARY', Path(tmp)), \
             patch('downloads.copy_media', side_effect=copy), patch('benchmarks.probe', return_value=(60, {'audio'})), \
             patch.object(music_intake, '_audit', return_value={'status':'已批准'}):
            track=music_intake.auto_supplement('factory',provider=lambda keyword:[candidate])
            self.assertTrue(track.is_file())
            self.assertEqual(music_intake.auto_supplement('factory'),track)

    def test_unproven_and_short_tracks_are_rejected(self):
        candidate = {'title':'Track', 'author':'Composer', 'source_url':'https://douyin.com/video/123',
                     'audio_url':'https://cdn.example.test/full.m4a', 'track_id':'456',
                     'rights_url':'https://example.test/license', 'asset_kind':'complete_original_track',
                     'commercial_use':True, 'duration_seconds':60}
        for bad in ({'commercial_use':False}, {'asset_kind':'video_soundtrack'}, {'duration_seconds':15}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                music_intake._validate_proof(dict(candidate, **bad))

    def test_existing_vocal_review_is_required_for_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); library=root/'music'; library.mkdir()
            reviews=root/'内容生产数据'/'配乐库'; reviews.mkdir(parents=True)
            track=library/'x.m4a'; track.write_bytes(b'fixture'); sha=music_intake._hash(track)
            row={'sha256':sha,'decoded':True,'vocal':'无明显人声',
                 'full_track_features':{'seconds':60,'rms_dbfs':-18}}
            (library/'音频分析.json').write_text(json.dumps({'tracks':[row]}),encoding='utf8')
            review=reviews/'全曲人声复核.json'
            with patch.object(music_intake,'LIBRARY',library), patch('runtime_root.runtime_root',return_value=root), \
                 patch('subprocess.run'), patch('subprocess.Popen') as worker:
                self.assertEqual(music_intake._audit(track,sha)['status'],'待全曲人声复核')
                worker.assert_called_once()
                review.write_text(json.dumps({'tracks':[{'sha256':sha,'status':'确认唱歌'}]},ensure_ascii=False),encoding='utf8')
                with self.assertRaises(ValueError): music_intake._audit(track,sha)
                review.write_text(json.dumps({'tracks':[{'sha256':sha,'status':'全曲复核未确认唱歌'}]},ensure_ascii=False),encoding='utf8')
                self.assertEqual(music_intake._audit(track,sha)['status'],'已批准')
