import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src/MixCut/Resources/Brand'))
from v2_video import _subtitle_screens


class SpokenSubtitleTest(unittest.TestCase):
    def test_agency_name_stays_on_one_screen(self):
        line = '产品检查证书由香港食物环境卫生署出具，是产品可食用的依据。'
        screens = _subtitle_screens([(line, None, 0.25, 5.5)])
        self.assertEqual([s['text'] for s in screens], ['产品检查证书由香港食物环境卫生署出具，', '是产品可食用的依据。'])
        self.assertEqual(screens[0]['end'], screens[1]['start'])
        self.assertEqual((screens[0]['start'], screens[-1]['end']), (0.25, 5.5))
