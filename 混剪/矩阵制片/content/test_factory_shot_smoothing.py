import unittest
from factory_shot_smoothing import smooth_shots

def shot(sha,first,last,start,end,offset=0):
 return {'sha256':sha,'file':sha+'.mp4','first':first,'last':last,'start':start,'end':end,'original_sha256':sha,'original_offset':offset}

class SmoothingTests(unittest.TestCase):
 def test_absorb_short_preserves_timeline(self):
  a=shot('a',0,30,0,1.2);b=shot('b',30,35,0,.2);c=shot('c',35,60,0,1)
  out=smooth_shots([a,b,c],[{'first':0,'last':60,'text':'食品混料'}],[{'sha256':'a','start':0,'end':2,'reviewed':True},{'sha256':'c','start':0,'end':1,'reviewed':True}])
  self.assertEqual([(s['first'],s['last']) for s in out],[(0,35),(35,60)]);self.assertAlmostEqual(out[0]['end'],1.4);self.assertEqual(b['last'],35)
 def test_reject_overlap_and_semantic_boundary(self):
  shots=[shot('a',0,25,0,1),shot('b',25,30,0,.2)]
  out=smooth_shots(shots,[{'first':0,'last':30,'text':'混料'}],[{'sha256':'a','start':0,'end':2,'reviewed':True}],{'a':[(1.01,1.5)]})
  self.assertEqual(len(out),1)
  self.assertLessEqual(out[0]['end'],1.01)
  longer=[shot('a',0,25,0,1),shot('b',25,39,0,.56)]
  with self.assertRaisesRegex(ValueError,'需补镜'):
   smooth_shots(longer,[{'first':0,'last':39,'text':'混料'}],[{'sha256':'a','start':0,'end':2,'reviewed':True}],{'a':[(1.01,1.8)]})
  with self.assertRaisesRegex(ValueError,'需补镜'):
   smooth_shots(shots,[{'first':0,'last':25,'text':'混料'},{'first':25,'last':30,'text':'检验'}],[{'sha256':'a','start':0,'end':2,'reviewed':True}])
 def test_reverse_extension_and_thirteen_frame_threshold(self):
  shots=[shot('b',0,5,0,.2),shot('a',5,30,1,2)]
  out=smooth_shots(shots,[{'first':0,'last':30,'text':'工序'}],[{'sha256':'a','start':.5,'end':2,'reviewed':True}],min_frames=13)
  self.assertEqual(len(out),1);self.assertAlmostEqual(out[0]['start'],.8);self.assertEqual((out[0]['first'],out[0]['last']),(0,30))

 def test_replacement_requires_visible_matching_process_and_free_source(self):
  shots=[shot('a',0,25,0,1),shot('b',25,30,0,.2)]
  reg=[{'file':'mix.mp4','sha256':'mix','start':0,'end':3,'reviewed':True,'description':'食品混料机粉料',
        'dosage_tags':['粉剂'],'stage_tags':['原料处理']}]
  notes=[];out=smooth_shots(shots,[{'first':0,'last':30,'text':'混料机内处理粉料'}],reg,allow_replacement=True,notes=notes)
  self.assertEqual(len(out),1);self.assertEqual(out[0]['sha256'],'mix');self.assertEqual(out[0]['last'],30);self.assertEqual(len(notes),1)
  with self.assertRaises(ValueError):smooth_shots(shots,[{'first':0,'last':30,'text':'香港万物荟本厂混料'}],reg,allow_replacement=True)
  with self.assertRaises(ValueError):smooth_shots(shots,[{'first':0,'last':30,'text':'混料机内处理粉料'}],reg,{'mix':[(0,3)]},allow_replacement=True)

 def test_cross_sentence_requires_same_segment_and_visible_process(self):
  shots=[shot('a',0,25,0,1),shot('b',25,30,0,.2)]
  reg=[{'file':'own.mp4','sha256':'a','start':0,'end':2,'reviewed':True,'description':'食品混料机粉料'}]
  cues=[{'first':0,'last':25,'text':'混料机处理粉料'},{'first':25,'last':30,'text':'再看下一步'}]
  out=smooth_shots(shots,cues,reg,segments=[(0,30)])
  self.assertEqual(len(out),1)
  with self.assertRaises(ValueError):smooth_shots(shots,cues,reg,segments=[(0,25),(25,30)])

 def test_short_shot_borrows_frames_from_long_neighbors(self):
  shots=[shot('a',0,35,0,1.4),shot('b',35,50,1,1.6),shot('c',50,85,0,1.4)]
  reg=[{'sha256':'b','start':.5,'end':2,'reviewed':True}]
  out=smooth_shots(shots,[{'first':0,'last':85,'text':'工厂生产'}],reg)
  self.assertEqual([x['last']-x['first'] for x in out],[35,25,25])
  self.assertEqual(out[0]['first'],0);self.assertEqual(out[-1]['last'],85)

if __name__=='__main__':unittest.main()
