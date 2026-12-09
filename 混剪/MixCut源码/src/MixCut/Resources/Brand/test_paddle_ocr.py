from runtime_paths import path as runtime_path
import json,unittest
from pathlib import Path
from paddle_ocr import numeric_track
from shot_cleanup import noise_candidates,ShotCleanupError

class PaddleTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  root=Path(str(runtime_path('workspace') / '矩阵制片/内容生产数据/验收样例/20261202-自动清理字幕初测'))
  cls.rows=json.loads((root/'PaddleOCR-自然字字幕对照.json').read_text(encoding='utf-8'))
  cls.images=json.loads((root/'PaddleOCR独立四图.json').read_text(encoding='utf-8'))
 def test_natural_numbers_move_not_static_caption(self):
  self.assertIsNotNone(numeric_track(self.rows[:3],[.247,4.2,8.15]))
  self.assertIsNone(numeric_track(self.rows[3:],[.225,.9,1.575]))
 def test_paddle_catches_ocr_missed_glyph(self):
  self.assertTrue(any(x['text']=='年' and x['score']>.99 for x in self.images[1]['lines']))
  with self.assertRaises(ShotCleanupError):noise_candidates([self.images[1]])

if __name__=='__main__':unittest.main()
