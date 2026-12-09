import sys,unittest
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
sys.path.insert(0,'F:/codex/矩阵制片/content')
from matching import allocate_spoken_cues
class Cues(unittest.TestCase):
 def test_exact_interval_and_gap(self):
  good={'id':'a','file':'a.mp4','sha':'abc','start':1,'end':8,'text':'条包'}
  short={'id':'b','file':'b.mp4','sha':'def','start':0,'end':1,'text':'条包'}
  def choose(spec,items,used,length,db):
   if spec['cue']=='规格单':raise ValueError('缺规格单实拍或示意')
   self.assertEqual(set(items),{'a','b'});return good,1
  with patch('v2_video._pick',side_effect=choose):
   used=[];v=allocate_spoken_cues(None,[('条包',None,0,3),('规格单',None,3,6)],{'a':good,'b':short},used)
  self.assertEqual(v['shots'][0]['length'],3);self.assertEqual(v['shots'][0]['cue'],'条包');self.assertEqual(v['gaps'][0]['text'],'规格单');self.assertEqual(len(used),1)
 def test_adjacent_same_illustration_stays_continuous(self):
  item={'id':'a','file':'diagram.mp4','sha':'abc','start':0,'end':4,'text':'画面示意 需求清单'}
  with patch('v2_video._pick',return_value=(item,0)):
   result=allocate_spoken_cues(None,[('写清楚',None,0,2),('需求单',None,2,5)],{'a':item},[])
  self.assertEqual(len(result['shots']),1)
  self.assertEqual(result['shots'][0]['length'],5)
  self.assertTrue(result['shots'][0]['illustration_hold'])
 def test_reference_copy_cannot_prove_company_factory(self):
  from v2_video import _pick
  with TemporaryDirectory() as folder:
   path=Path(folder)/'copy.mp4';path.write_bytes(b'fixture')
   item={'file':str(path),'text':'参考来源 手持条包','start':0,'end':5}
   with patch('v2_video.sha',return_value='a'),patch('v2_video.excluded_factory_media',return_value=False):
    with self.assertRaisesRegex(ValueError,'参考来源'):
     _pick({'file':str(path),'cue':'万物荟工厂实拍'}, {'a':item},[],1,None)
 def test_binding_invalidated_when_text_changes(self):
  result=allocate_spoken_cues(None,[('改后的句子',None,0,2)],{},[],{'text_sha256':'old','lines':[]},'改后的句子')
  self.assertIn('已失效',result['gaps'][0]['reason'])
 def test_binding_joins_two_bounded_shots(self):
  import hashlib
  text='确认样品'
  a={'id':'a','file':'a.mp4','sha':'a','start':0,'end':2,'text':'实拍'}
  b={'id':'b','file':'b.mp4','sha':'b','start':1,'end':3,'text':'画面示意'}
  binding={'text_sha256':hashlib.sha256(text.encode()).hexdigest(),'lines':[{'index':0,'shots':[{'id':'a','start':0,'end':2},{'id':'b','start':1,'end':3}]}]}
  with patch('v2_video._pick',return_value=(a,0)):
   result=allocate_spoken_cues(None,[(text,None,0,4)],{'a':a,'b':b},[],binding,text)
  self.assertFalse(result['gaps']);self.assertEqual([x['length'] for x in result['shots']],[2,2])
if __name__=='__main__':unittest.main()

