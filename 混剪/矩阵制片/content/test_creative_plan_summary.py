import copy,json,sqlite3,unittest
from unittest.mock import patch
import store,studio,v2_generation as v

class SummaryTests(unittest.TestCase):
 def setUp(self):
  self.db=sqlite3.connect(':memory:');self.db.row_factory=sqlite3.Row
  self.db.execute('create table refs(id text primary key,rev integer,title text,data text)')
  self.variants=[{'id':'a','angle_type':'判断顺序','hook_type':'痛点提问型','object':'旧对象','opening':'旧开头','title_lines':['标题','副题'],'lines':['旧开头'],'shots':[''],'status':'待审批'}, {'id':'b','angle_type':'二选一','hook_type':'对比选择型','object':'另一对象','opening':'另一开头','title_lines':['其他','副题'],'lines':['另一开头'],'shots':[''],'status':'已通过','approval':{'id':'protected'}}]
  self.data={'title':'测试','duration':20,'v2':{'kind':'spoken','variants':copy.deepcopy(self.variants),'creative_plans':[{'opening':'过时'}]}}
  self.db.execute('insert into refs values(?,?,?,?)',('r',1,'测试',json.dumps(self.data,ensure_ascii=False)))
 def tearDown(self): self.db.close()
 def test_read_projects_without_writing_and_preserves_variants(self):
  ref=store.load_ref(self.db,'r');self.assertEqual(ref['v2']['creative_plans'][0]['opening'],'旧开头');self.assertEqual(ref['v2']['variants'],self.variants)
  self.assertEqual(json.loads(self.db.execute('select data from refs').fetchone()[0]),self.data)
 def test_normal_edit_saves_current_summary_and_preserves_other_approval(self):
  cfg={'rules':{'categories':[]}}; req={'action':'v2-edit','id':'r','rev':1,'variant':'a','title_lines':['标题','副题'],'lines':['新的正文开头'],'shots':[''],'angle_type':'时间点','hook_type':'避坑提醒型','object':'新对象','uses_source_hook':'no','hook_reason':'新理由'}
  with patch('writing_model.open_writer'),patch.object(studio,'production_voice',return_value='真真'),patch.object(studio,'settings',return_value=cfg),patch.object(studio,'policy_key',return_value='p'),patch.object(studio,'state',return_value={}),patch.object(v,'recent_voice_rate',return_value=None),patch.object(v,'audit_attribution'),patch.object(v,'review_v2',return_value={'a':{'level':'pass'}}),patch.object(v,'company_ending_issue',return_value=''):
   studio.dispatch(self.db,req,None)
  saved=json.loads(self.db.execute('select data from refs').fetchone()[0])['v2']
  self.assertEqual(saved['creative_plans'][0],{'angle_type':'时间点','hook_type':'避坑提醒型','object':'新对象','opening':'新的正文开头'})
  self.assertEqual(saved['variants'][1],self.variants[1])
if __name__=='__main__':unittest.main()
