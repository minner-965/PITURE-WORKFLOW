import unittest
from voice_timeline import join,RATE,split_spoken_clauses,sentence_texts
class VoiceTimeline(unittest.TestCase):
 def test_natural_boundary_not_unbounded(self):
  sound=b'\x00\x20'*(RATE//2);silence=b'\0\0'*(RATE//20)
  out,starts,gaps=join([[sound+silence],[sound+silence],[sound]])
  self.assertAlmostEqual(gaps[0]['added_seconds'],.33,places=2)
  self.assertAlmostEqual(len(out)/2/RATE,1.5+.1+.66+.34,places=2)
 def test_existing_pause_is_not_duplicated(self):
  sound=b'\x00\x20'*(RATE//2);silence=b'\0\0'*int(.4*RATE)
  _,_,gaps=join([[sound+silence],[sound]])
  self.assertEqual(gaps[0]['added_seconds'],0)
 def test_parenthetical_after_period_belongs_to_previous_sentence(self):
  text='先核对。(测试)下一句。'
  self.assertEqual(sentence_texts([text]),['先核对。(测试)','下一句。'])
  self.assertEqual(''.join(sentence_texts([text])),text)
 def test_clauses_preserve_nested_and_inner_punctuation(self):
  text='先核对，（标签，含量）。(测试)下一句！'
  result=split_spoken_clauses(text,'，。！？；：、!?;')
  self.assertEqual(result,['先核对，（标签，含量）。(测试)','下一句！'])
  self.assertEqual(''.join(result),text)
 def test_unclosed_parentheses_are_never_discarded(self):
  text='确认。（尚未闭合下一句。'
  self.assertEqual(''.join(split_spoken_clauses(text)),text)
if __name__=='__main__':unittest.main()
