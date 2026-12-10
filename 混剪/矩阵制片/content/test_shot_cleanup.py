import tempfile, unittest, json
from pathlib import Path
import shot_cleanup as c
from source_caption_guard import verify_auto_cleanup

class ShotCleanupTests(unittest.TestCase):
 def test_maximum_clear_crop_honours_source_dimensions_and_area(self):
  self.assertEqual(c.clear_crop_candidates([[0,0,1080,180],[0,1720,1080,200]],1080,1920)[0],[0,180,1080,1540])
  self.assertEqual(c.clear_crop_candidates([[0,450,1080,1050]],1080,1920),[])
  self.assertEqual(c.clear_crop_candidates([[0,0,20,20]],520,1920),[])
  self.assertTrue(c.clear_crop_candidates([[0,0,20,20]],700,1920))
 def test_combines_ocr_and_qr(self):
  a=[{'lines':[{'box':[100,100,40,30]}]}]
  b=[{'lines':[],'detected_boxes':[[100,100,40,30]]}]
  boxes=c.detected_regions(a,b,[[[900,100,60,60]]],1080,1920)
  self.assertEqual(len(boxes),2)
 def test_clear_window_accepts_one_and_two_seconds(self):
  for duration, expected in ((0.99,[]),(1.0,[(0.0,1.0)]),(2.0,[(0.0,2.0)])):
   with self.subTest(duration=duration):
    self.assertEqual(c.clear_time_windows([0,duration],duration,[{},{}],[{},{}],[[],[]]),expected)
 def test_tries_next_crop_then_inpainting(self):
  from unittest.mock import patch
  info={'width':1080,'height':1920}
  with patch.object(c,'detected_regions',return_value=[[10,10,40,40]]), \
       patch.object(c,'clear_crop_candidates',return_value=[[0,100,1080,1800],[100,0,980,1900]]), \
       patch.object(c,'_try_clean_regions',side_effect=[c.ShotCleanupError('动作被裁掉'),c.ShotCleanupError('动作被裁掉'),{'file':'clean'}]) as attempt:
   self.assertEqual(c.clean_detected_regions('input','a','out',info,[0,1,2],[],[],[],'tmp'),{'file':'clean'})
   self.assertEqual(attempt.call_count,3)
   self.assertIsNone(attempt.call_args.args[10])
   self.assertEqual(len(attempt.call_args.args[12]),2)
 def test_sampling_is_bounded(self):
  self.assertEqual(len(c.positions(1)),3)
  self.assertGreaterEqual(len(c.positions(5)),10)
  with self.assertRaises(c.ShotCleanupError): c.positions(12.1)
 def test_hash_mismatch_is_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'x';p.write_bytes(b'hello')
   with self.assertRaisesRegex(c.ShotCleanupError,'SHA'):c.clean_shot(p,source_sha='0'*64,output_dir=d)
 def test_unverified_evidence_is_rejected(self):
  with self.assertRaises(ValueError):verify_auto_cleanup('unused',{'policy':'shot-cleanup-v3'})
 def test_old_cache_is_not_accepted(self):
  with self.assertRaises(ValueError):verify_auto_cleanup('unused',{'policy':'shot-cleanup-v2','verification_passed':True})
 def test_classifier_fails_closed(self):
  self.assertEqual(c.category('解说字幕'),'字幕')
  self.assertEqual(c.category('没法判断'),'不确定')
if __name__=='__main__':unittest.main()


class SentenceAnswerTest(unittest.TestCase):
    def test_denying_sentences_map_to_tokens_and_doubt_does_not(self):
        from shot_cleanup import canonical_answer, overlay_clear
        q1='画面中是否还有文字、数字、品牌标识、水印或二维码？完全没有回答无字，否则回答有字。'
        q2='画面是否有后期添加的字幕、标题、水印、标识、二维码、圆圈或箭头？仅在明确完全没有时回答无叠加，否则回答有或不确定。'
        self.assertEqual(canonical_answer('画面中没有文字、数字、品牌标识、水印或二维码。', q1), '无字')
        self.assertEqual(canonical_answer('画面中没有后期添加的字幕、标题、水印。', q2), '无叠加')
        for doubtful in ('画面右下角有水印', '没有文字，但有一个标识', '可能没有文字', '有字'):
            self.assertNotIn(canonical_answer(doubtful, q1), ('无字', '无叠加'))
        self.assertTrue(overlay_clear(['无叠加', '无叠加', '有']))
        self.assertFalse(overlay_clear(['有', '有', '无叠加']))
