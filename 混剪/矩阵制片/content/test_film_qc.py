from runtime_paths import path as runtime_path
import unittest,hashlib,tempfile
from pathlib import Path
from unittest.mock import patch
import film_qc

class FilmQCTests(unittest.TestCase):
 def test_caption_timeline_normalizes_punctuation_but_preserves_meaning(self):
  subs=[{'text':'浓度 3.5% 范围 A1-2','start':0,'end':1}]
  cards=[{'id':0,'text':'浓度 3.5% 范围 A1-2','first':0,'last':25}]
  self.assertEqual(film_qc.validate_caption_timeline('浓度：3.5%，范围 A1-2。',subs,cards),cards)
  for text in ('浓度 3.6% 范围 A1-2','浓度 3.5 范围 A1-2','浓度 3.5% 范围 A1-3'):
   with self.assertRaises(ValueError):film_qc.validate_caption_timeline('浓度：3.5%，范围 A1-2。',[{**subs[0],'text':text}],cards)
  with self.assertRaises(ValueError):film_qc.validate_caption_timeline('浓度：3.5%，范围 A1-2。',[{**subs[0],'text':'浓度 3.5%，范围 A1-2'}],cards)
  with self.assertRaises(ValueError):film_qc.validate_caption_timeline('浓度：3.5%，范围 A1-2。',subs,[{**cards[0],'text':'浓度 3.5%，范围 A1-2'}])
  with self.assertRaises(ValueError):film_qc.validate_caption_timeline('浓度：3.5%，范围 A1-2。',subs,[{**cards[0],'last':24}])
 def test_six_db_boundaries(self):
  self.assertEqual([film_qc.mix_gap_valid(x,6,1.5) for x in (4.499,4.5,6,7.5,7.501)],[False,True,True,True,False])
 def test_last_caption_uses_ceil_and_previous_end(self):
  layout={'intro_caption_px':65,'body_caption_px':93}
  mark={'title_end_frame':51}
  self.assertEqual(film_qc._caption_size(layout,{'first':3},mark),65)
  self.assertEqual(film_qc._caption_size(layout,{'first':51},mark),93)
  subs=[{'text':'甲','start':0,'end':1.0},{'text':'乙','start':.998,'end':2.008}]
  cards=[{'id':0,'text':'甲','first':0,'last':25},{'id':1,'text':'乙','first':25,'last':51}]
  self.assertEqual(film_qc.validate_caption_timeline('甲，乙。',subs,cards),cards)
 def test_srt_checks_text_spacing_and_quantized_time(self):
  with tempfile.TemporaryDirectory() as folder:
   video=Path(folder)/'film.mp4';srt=video.with_suffix('.srt');cards=[{'text':'甲 乙','first':0,'last':51}]
   correct=film_qc.format_srt(cards);srt.write_text(correct,encoding='utf8')
   self.assertEqual(film_qc.validate_caption_srt(srt,video,cards),hashlib.sha256(srt.read_bytes()).hexdigest())
   for bad in (correct.replace('甲 乙','甲乙'),correct.replace('甲 乙','甲，乙'),correct.replace('00:00:02,040','00:00:02,000')):
    srt.write_text(bad,encoding='utf8')
    with self.assertRaises(ValueError):film_qc.validate_caption_srt(srt,video,cards)
 def test_missing_film_is_rejected(self):
  report=film_qc.check_film({'file':'not-present.mp4'},script_text='测试。',title_lines=['测试'])
  self.assertFalse(report['passed']);self.assertEqual(report['findings'][0]['check'],'file')
 def test_report_fields_allow_targeted_repair(self):
  report=film_qc.check_film({'file':'not-present.mp4'},script_text='测试。',title_lines=['测试'])
  for finding in report['findings']:
   self.assertTrue({'check','reason','repair','shot_index','line_index'} <= set(finding))

 def test_particle_second_asr_and_near_sound_review(self):
  data=b'pcm';sha=hashlib.sha256(data).hexdigest()
  with patch('voice_qc.independent_whisper',return_value={'model':'whisper.cpp ggml-large-v3-turbo','pcm_sha256':sha,'text':'卖得好'}):
   self.assertTrue(film_qc.confirm_sentence(data,'卖得好',{'tokens':list('卖的好')})['passed'])
   detail=film_qc.confirm_sentence(data,'跟他走',{'tokens':list('给他走')})
   self.assertTrue(detail['passed']);self.assertEqual(detail['recognized'],'给他走')
 def test_glyph_rejects_deliberate_wrong_character(self):
  folder=Path(str(runtime_path('workspace') / '矩阵制片/内容生产数据/验收样例/方案一-20261202/隔离换镜复验'))
  for name,passed in [('字幕第10屏.png',True),('字幕第10屏-隔离错字.png',False)]:
   result=film_qc.worker({'kind':'caption_match','image':str(folder/name),'text':'香港万物荟保健食品工厂会逐项留好记录，','size':93,'baseline':1524})
   self.assertEqual(result['precision']>=.998 and result['recall']>=.94,passed)

if __name__=='__main__':unittest.main()
