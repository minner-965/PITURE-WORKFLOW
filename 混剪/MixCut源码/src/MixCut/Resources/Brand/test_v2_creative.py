"""Writing generation uses one batch, one independent review and at most one repair."""
import unittest
from unittest.mock import patch
import v2_generation as v

class CreativeTests(unittest.TestCase):
 def draft(self,bad=False):
  return {'angle_type':'判断顺序','hook_type':'痛点提问型','object':'首次订单','opening':'第一次做要先问什么？','uses_source_hook':'yes','hook_reason':'针对首次订单','title_top':'跨境订单先问什么','title_bottom':'备货前核对','lines':['第一次做这批货，先问清什么？',('产品' if bad else '这批货')+'要先核对成分和目标仓。'+'这批货出发前先把要求问清，避免做完后才发现不能入仓。'*5,'把初步配方和目标仓告诉香港万物荟保健食品工厂，我们先核对要求，避免这批货白做。']}
 def run_generation(self,responses):
  class Model:
   def __init__(self):self.prompts=[]
   def ask(self,prompt,schema):self.prompts.append(prompt);return responses[len(self.prompts)-1]
  m=Model();cfg={'enabled':True,'brand':{'name':'香港万物荟'},'rules':{'categories':[]}}
  with patch.object(v,'stage_script',return_value='授权话术'):
   result=v.generate({'duration':0},cfg,m,'spoken','入仓前要先了解成分要求。',1,stage_override='bonded')
  return m,result
 def data(self,bad=False):return {'stage':'bonded','reason':'涉及入仓','drafts':{'draft1':self.draft(bad)}}
 def test_valid_once_and_independent_review(self):
  m,r=self.run_generation([self.data(),{'issues':[]}]);self.assertEqual(len(m.prompts),2);self.assertEqual(r['variants'][0]['lines'],self.draft()['lines']);self.assertNotIn('service_focus',r['variants'][0])
 def test_crossborder_repair_once(self):
  m,r=self.run_generation([self.data(True),{'issues':[]},self.data()]);self.assertEqual(len(m.prompts),3);self.assertIn('跨境用语漏项',m.prompts[2])
 def test_persistent_crossborder_is_blocked(self):
  with self.assertRaisesRegex(ValueError,'跨境用语漏项'):self.run_generation([self.data(True),{'issues':[]},self.data(True)])
 def test_three_in_one_call_keeps_existing_batch_unchanged(self):
  import copy
  rows=[self.draft() for _ in range(3)]
  for row,angle,hook,obj,opening in zip(rows,['判断顺序','二选一','时间点'],['痛点提问型','对比选择型','避坑提醒型'],['首次订单','不同仓库','备货时点'],['第一次做要先问什么？','两个仓库该怎么选？','什么时候核对才不晚？']):
   row.update(angle_type=angle,hook_type=hook,object=obj,opening=opening,uses_source_hook='no')
   row['lines'][0]=opening
  raw={'stage':'bonded','reason':'涉及入仓','drafts':{f'draft{i+1}':row for i,row in enumerate(rows)}}
  class Model:
   def __init__(self):self.calls=0
   def ask(self,prompt,schema):
    self.calls+=1
    return raw if self.calls==1 else {'issues':[]}
  model=Model();previous={'variants':[{'angle_type':'误区纠正','hook_type':'结果前置型','object':'已出片旧订单','opening':'旧订单有哪些错误？','lines':['旧稿'],'status':'已通过'}]};before=copy.deepcopy(previous)
  cfg={'enabled':True,'brand':{'name':'香港万物荟'},'rules':{'categories':[]}}
  with patch.object(v,'stage_script',return_value='授权话术'):
   result=v.generate({'duration':0},cfg,model,'spoken','入仓前要问清楚。',3,previous=previous,stage_override='bonded')
  self.assertEqual(model.calls,2);self.assertEqual(len(result['variants']),3);self.assertEqual(previous,before)
 def test_false_review_quote_is_dropped_not_acted_on(self):
  m,result=self.run_generation([self.data(),{'issues':[{'draft':'draft1','quote':'不存在','rule':'授权话术','reason':'问题','suggestion':'修改'}]}])
  self.assertEqual(len(m.prompts),2);self.assertNotIn('before_revision_issues',result['variants'][0]['review'])
 def test_review_quote_matches_without_punctuation_and_group_key(self):
  draft=self.data()['drafts']['draft1'];line=draft['lines'][0]
  loose=line.replace('，','').replace('。','')
  m,result=self.run_generation([self.data(),{'issues':[{'draft':'整组','quote':loose,'rule':'授权 话术','reason':'问题','suggestion':'修改'}]},self.data()])
  self.assertEqual(len(m.prompts),3);self.assertEqual(result['variants'][0]['review']['before_revision_issues'][0]['draft'],'draft1')
if __name__=='__main__':unittest.main()
