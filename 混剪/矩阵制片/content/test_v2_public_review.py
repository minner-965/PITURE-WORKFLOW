import unittest
from v2_generation import review_v2
class Stub:
 def __init__(self,bad=False):self.bad=bad;self.prompts=[]
 def ask(self,prompt,schema):
  self.prompts.append(prompt)
  return {k:({'risk_level':'warn','issues':[{'quote':'虚构原句','rule':'虚构规则','reason':'原因','suggestion':'建议'}]} if self.bad else {'risk_level':'pass','issues':[]}) for k in schema['properties']}
class Tests(unittest.TestCase):
 def setUp(self):self.cfg={'enabled':True,'brand':{'name':'香港万物荟'},'rules':{'categories':[]}};self.v={'id':'a','stage':'ecommerce','lines':['平台规则没看清可能上不了架，先核对，避免踩坑。']}
 def test_history_context_and_no_false_claim(self):
  m=Stub();out=review_v2(m,[self.v],self.cfg,historical=True)
  self.assertEqual('pass',out['a']['level']);self.assertIn('不因后来新增的跨境命名',m.prompts[0]);self.assertIn('上不了架是可能风险',m.prompts[0]);self.assertIn('三件事',m.prompts[0]);self.assertIn('跨境电商选品',m.prompts[0])
 def test_reject_fabricated_quotes(self):
  with self.assertRaises(ValueError):review_v2(Stub(True),[self.v],self.cfg)
 def test_reject_fabricated_rule_with_valid_quote(self):
  class WrongRule:
   def ask(self,prompt,schema):return {'a':{'risk_level':'warn','issues':[{'quote':'平台规则没看清','rule':'杜撰的规则文本','reason':'原因','suggestion':'建议'}]}}
  with self.assertRaisesRegex(ValueError,'真实规则'):review_v2(WrongRule(),[self.v],self.cfg)
 def test_skill_example_ending_detected_in_history(self):
  import re
  from stages import skill_text
  example=re.search(r'结尾只说“([^”]+)”',skill_text()).group(1)
  variant=dict(self.v,lines=['老板先看看自己的产品。',example+'。'])
  result=review_v2(Stub(),[variant],self.cfg,historical=True)['a']
  self.assertEqual('warn',result['level']);self.assertEqual(example,result['local'][0]['quote'])
 def test_extra_words_do_not_match_exact_example(self):
  import re
  from stages import skill_text
  example=re.search(r'结尾只说“([^”]+)”',skill_text()).group(1)
  result=review_v2(Stub(),[dict(self.v,lines=[example+'，再帮你核对。'])],self.cfg,historical=True)['a']
  self.assertEqual('pass',result['level'])
if __name__=='__main__':unittest.main()

