import sys
import json
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src/MixCut/Resources/Brand'))
from shot_cleanup import clear_crop_candidates, clear_time_windows, physical_panel_candidates, recheck_physical_panel, probe, clean_shot, ShotCleanupError


class CleanupPolicyTests(unittest.TestCase):
    def test_crop_minimum_dimensions(self):
        self.assertEqual(clear_crop_candidates([[0, 0, 1080, 1200]], 1080, 1920)[0], [0, 1200, 1080, 720])
        self.assertEqual(clear_crop_candidates([[0, 0, 1080, 1400]], 1080, 1920), [])

    def test_crop_uses_original_display_area(self):
        self.assertTrue(clear_crop_candidates([[0, 0, 1080, 1200]], 1080, 1920))
        self.assertFalse(clear_crop_candidates([[0, 0, 1080, 1200]], 1080, 1920, (2160, 3840)))

    def test_probe_applies_rotation_to_display_size(self):
        meta = {'format': {'duration': '2'}, 'streams': [{'codec_type': 'video', 'index': 0,
            'width': 1920, 'height': 1080, 'side_data_list': [{'rotation': -90}]}]}
        with patch('shot_cleanup.command', return_value=json.dumps(meta).encode()):
            info = probe('x.mp4')
        self.assertEqual((info['width'], info['height']), (1080, 1920))

    def test_window_is_contiguous_and_at_least_one_and_half_seconds(self):
        empty = {'lines': []}
        dirty = {'lines': [{'box': [1, 1, 1, 1]}]}
        paddle = {'lines': [], 'detected_boxes': []}
        times = [.25, .75, 1.25, 1.75, 2.25, 2.75]
        self.assertEqual(clear_time_windows(times, 3, [dirty, empty, empty, empty, empty, dirty], [paddle]*6, [[]]*6), [(0.5, 2.5)])
        self.assertEqual(clear_time_windows(times[:3], 1.5, [empty, dirty, empty], [paddle]*3, [[]]*3), [])

    def test_panel_allowlist_rejects_brand_phone_and_qr(self):
        def safe(text, qr=None):
            return physical_panel_candidates([{'lines': [{'text': text, 'box': [10, 10, 80, 30]}]}],
                [{'lines': [], 'detected_boxes': [[10, 10, 80, 30]]}], [qr or []])
        self.assertTrue(safe('温度 36℃'))
        self.assertTrue(safe('启动'))
        self.assertFalse(safe('ABC品牌'))
        self.assertFalse(safe('13812345678'))
        self.assertFalse(safe('130-1234-5678'))
        self.assertFalse(safe('温度 36℃', [[1, 1, 20, 20]]))

    def test_cleanup_preserves_transient_errors(self):
        with patch('shot_cleanup.record_rejection'):
            with patch('shot_cleanup._clean_shot', side_effect=TimeoutError('busy')):
                with self.assertRaises(TimeoutError):
                    clean_shot('x', source_sha='0'*64, output_dir='.')
            with patch('shot_cleanup._clean_shot', side_effect=RuntimeError('GPU unavailable')):
                with self.assertRaises(RuntimeError):
                    clean_shot('x', source_sha='0'*64, output_dir='.')
            with patch('shot_cleanup._clean_shot', side_effect=ValueError('unsafe')):
                with self.assertRaises(ShotCleanupError):
                    clean_shot('x', source_sha='0'*64, output_dir='.')

    def test_panel_requires_positive_visual_review(self):
        w = [{'lines': [{'text': '启动', 'box': [10, 10, 80, 30]}]}]
        p = [{'lines': [], 'detected_boxes': [[10, 10, 80, 30]]}]
        with patch('shot_cleanup.visual', return_value=['安全']):
            self.assertEqual(recheck_physical_panel('x.mp4', [1.0], w, p, [[]]), ['安全'])
        with patch('shot_cleanup.visual', return_value=['不安全']):
            self.assertEqual(recheck_physical_panel('x.mp4', [1.0], w, p, [[]]), [])
        with patch('shot_cleanup.visual') as vision:
            w[0]['lines'][0]['text'] = '13812345678'
            self.assertEqual(recheck_physical_panel('x.mp4', [1.0], w, p, [[]]), [])
            vision.assert_not_called()

if __name__ == '__main__':
    unittest.main()
