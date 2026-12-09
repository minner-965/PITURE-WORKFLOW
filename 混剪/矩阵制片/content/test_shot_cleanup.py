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
