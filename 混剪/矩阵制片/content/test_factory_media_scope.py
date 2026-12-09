import unittest
from unittest.mock import patch
from pathlib import Path
from matching import excluded_factory_media, excluded_factory_shot, EXCLUDED_MEDIA_HASHES
from v2_video import _local_pick, _pick

class FactoryMediaScopeTests(unittest.TestCase):
    def test_unreviewed_network_candidate_cannot_auto_match(self):
        item = {'id':'x', 'sha':'a'*64, 'file':'E:/素材/网络素材/clip.mp4',
                'start':0, 'end':3, 'source_kind':'external', 'positive_description':'食品工厂混料',
                'visual_frames':[{'text':'食品工厂混料'}] * 3}
        with patch('v2_video.eligible_factory_sha', return_value=False) as eligibility:
            with self.assertRaisesRegex(ValueError, '本地已核画面不足'):
                _local_pick({'description':'食品工厂混料'}, {'x':item}, 1, None, '')
            eligibility.assert_called_once_with(item['sha'])

    def test_confirmed_hash_even_if_renamed_and_science_directory(self):
        digest = next(iter(EXCLUDED_MEDIA_HASHES))
        self.assertTrue(excluded_factory_media('renamed.mp4', digest))
        self.assertTrue(excluded_factory_media('E:/素材/手术镜头（剪辑/scene.mp4'))
        self.assertTrue(excluded_factory_media('E:/素材/仙佑非遗工厂_7480851215664827687/shot.mp4'))
        for name in ('口罩生产线.mp4', '医用口罩生产.mp4', '无纺布口罩压制.mp4', '膏药贴牌代工厂.mp4'):
            self.assertTrue(excluded_factory_media(name))
        for name in ('工人戴口罩操作食品生产线.mp4', '工人戴好口罩进入食品生产线.mp4', '佩戴医用口罩操作食品生产线.mp4', '食品压片机.mp4'):
            self.assertFalse(excluded_factory_media(name, 'a'*64))
        for name in ('食品包材打样.mp4', '贴瓶标.mp4', '粉剂条包包装机.mp4'):
            self.assertFalse(excluded_factory_media(name))  # Permitted for visual review.
        from factory_product_scope import classify_scene
        self.assertFalse(classify_scene('设备正在对果汁饮料瓶轧盖')['eligible'])
        self.assertTrue(excluded_factory_media('shot_01.mp4', source_title='膏药贴牌代工厂'))

    def test_medical_inserts_only(self):
        self.assertTrue(excluded_factory_shot('7595167837032419060', 38, 40))
        self.assertTrue(excluded_factory_shot('7595167837032419060', 60, 63))
        # Later scope review excluded this interview's remaining B-roll too;
        # its real reference text stays available for writing.
        self.assertTrue(excluded_factory_shot('7595167837032419060', 41, 50))
        self.assertFalse(excluded_factory_shot('other', 38, 40))
        self.assertFalse(excluded_factory_shot('7101164383224499497', 203.70, 206.30))
        self.assertFalse(excluded_factory_shot('7101164383224499497', 200, 202.72))
        self.assertTrue(excluded_factory_shot('7101164383224499497', 202.72, 203.70))
        self.assertTrue(excluded_factory_shot('7418151816195558694', 53.11, 54.61))
        self.assertFalse(excluded_factory_shot('7418151816195558694', 40, 49.84))
        import json
        source = Path(r'E:/MixCut-素材移除备份/20261130/医学科普插图')
        metadata = next(source.rglob('来源.json'), None)
        if metadata:
            data = json.loads(metadata.read_text('utf-8-sig'))
            if str(data.get('作品ID')) == '7595167837032419060':
                kept = [s for s in data['镜头'] if not excluded_factory_shot(data['作品ID'], s['start'], s['end'])]
                self.assertEqual(0, len(kept))

    def test_explicit_bound_file_cannot_bypass_exclusion(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp)/'renamed.mp4'; f.write_bytes(b'video')
            with patch('v2_video.sha', return_value=next(iter(EXCLUDED_MEDIA_HASHES))):
                with self.assertRaisesRegex(ValueError, '不属于食品'):
                    _pick({'file':str(f)}, {}, [], 1, None)

if __name__ == '__main__': unittest.main()
