import sys
import unittest
from pathlib import Path

BRAND = Path(__file__).resolve().parents[1] / 'src' / 'MixCut' / 'Resources' / 'Brand'
sys.path.insert(0, str(BRAND))
from stage_quality import body_issues

QUOTE = '我们香港万物荟保健食品工厂有相关的法务团队，去了解保税仓对于不同成分的政策。我们会先给你入仓建议，再往下做。'
FIRST = {'title_lines':['同样的配方，一个仓能进，另一个仓拒收？','入保税仓政策差异背后的隐藏风险'], 'lines':[
 '你有没有发现，同样的配方，一个仓能进，另一个仓直接拒收？',
 '这背后不是配方错了，是成分政策没对上。', '跨境保健品入保税仓，每个仓的政策都不一样。',
 '比如同一个风险成分，华南能进，华东不能进。', '你如果没提前确认，一进仓就卡住，钱和货都打水漂。',
 '生产前，必须和你打算入的仓同步确认成分政策。', QUOTE, '别等货发出去才发现，政策变了，那就晚了。']}
SECOND = {'title_lines':['跨境保健品入保税仓：两件事必须提前做','风险成分与仓区政策'], 'lines':[
 '两件事必须提前做：一是配方里有风险成分，二是在选仓前必须确认政策。',
 '你如果没提前确认，一进仓就卡住，钱和货都打水漂。',
 '同一个风险成分，在华南能进，华东不能进——政策差异，直接决定能否入仓。',
 '生产前，必须和你打算入的仓同步确认成分政策。', QUOTE, '别等货发出去才发现，政策变了，那就晚了。']}
# The approved standard's bonded-warehouse example, reproduced for regression.
EXAMPLE = {'title_lines':['做跨境保健品，为什么先选仓，再定配方？'], 'lines':[
 '做跨境保健品，我为什么劝你先选仓，再定配方？',
 '保健品想进内地，很多只能走跨境电商这条路，货要先进保税仓。',
 '问题是，每个保税仓对成分的入仓政策都不一样。',
 '同一个风险成分，在华南某个保税仓能进，到了华东某个保税仓，可能就进不去。',
 '你配方定了、货也做出来了，才发现进不了你选的那个仓。是换仓，还是改配方重做？',
 '所以定配方之前，先问清楚两件事：配方里有没有风险成分，你打算进的那个仓收不收。', QUOTE]}

class StageQualityTests(unittest.TestCase):
 def test_actual_trial_repetition_and_regional_overclaim(self):
  issues=body_issues(FIRST,[SECOND],'bonded',QUOTE)
  self.assertTrue(any('整句' in x for x in issues),issues)
  self.assertTrue(any('地区' in x for x in issues),issues)
  self.assertTrue(any('损失' in x for x in issues),issues)
 def test_standard_example_is_allowed(self):
  self.assertEqual([],body_issues(EXAMPLE,[],'bonded',QUOTE))
 def test_only_authorized_ending_is_exempt(self):
  one={'title_lines':['选仓顺序'],'lines':['定配方前先核对产品计划进的具体仓。',QUOTE]}
  two={'title_lines':['备货提醒'],'lines':['货做好才问仓可能需要调整发货安排。',QUOTE]}
  self.assertEqual([],body_issues(one,[two],'bonded',QUOTE))
 def test_partial_company_quote_exemption_is_literal_and_limited(self):
  a={'lines':['先核对目标仓。','香港万物荟保健食品工厂有相关的法务团队。']}
  b={'lines':['先确定销售计划。','香港万物荟保健食品工厂有相关的法务团队。']}
  self.assertEqual([],body_issues(a,[b],'bonded',QUOTE))
  a['lines'].append('确认配方与计划入仓的要求再继续采购。')
  b['lines'].append('确认配方与计划入仓的要求再继续采购。')
  self.assertTrue(any('整句' in x for x in body_issues(a,[b],'bonded',QUOTE)))
 def test_repunctuated_long_passage_is_detected(self):
  one={'lines':['先核对具体产品配方里的成分再向计划进入的保税仓确认政策。']}
  two={'lines':['先核对具体产品配方里的成分。再向计划进入的保税仓确认政策。']}
  self.assertTrue(any('连续重复' in x for x in body_issues(one,[two],'bonded')))
 def test_possible_and_specific_are_not_banned(self):
  text={'lines':['同一成分，华南有的仓可以进，华东某个仓可能不接收，需结合实际情况核对。', '如果没有提前确认，钱和货都可能打水漂。']}
  self.assertEqual([],body_issues(text,[],'bonded'))
 def test_title_and_opening_are_compared_from_text(self):
  one={'title_lines':['先问清楚'],'lines':['做跨境保健品之前，先问清楚目标仓。']}
  self.assertGreaterEqual(len(body_issues(one,[one],'label')),2)
 def test_label_rejects_unsupported_specific_verdicts_and_guarantees(self):
  for text in ['“增强免疫力”在某国是禁用词，国内却允许。',
               '“天然”在目标国根本不被允许。',
               '我们审核标签，确保每一句文案都合规。',
               '原料备好前，绝不允许改动。']:
   with self.subTest(text=text): self.assertTrue(body_issues({'lines':[text]},[],'label'),text)
 def test_label_allows_conditional_examples_and_review_actions(self):
  for text in ['标签上的“天然”能否在目标市场使用，先结合产品核对。',
               '同样的表述在不同销售地可能需要调整，生产前把标签文案交给工厂审核。',
               '生产前核对产地和销售地的标签要求，发现问题就修改。']:
   with self.subTest(text=text): self.assertEqual([],body_issues({'lines':[text]},[],'label'))
 def test_ingredient_and_certificate_concrete_overclaims(self):
  examples=[('ingredient','核完成分就能确保合规入关。'),('ingredient','出了问题，钱货全损。'),
            ('certificate','产品检查证书是可食用的唯一依据。'),
            ('certificate','如果没办证书，货一到海关直接拦截。'),
            ('certificate','同行因为有自由销售证才顺利通关。')]
  for stage,text in examples:
   with self.subTest(stage=stage,text=text): self.assertTrue(body_issues({'lines':[text]},[],stage),text)
 def test_final_scripts_and_qualified_or_negative_statements(self):
  texts=[('certificate','产品检查证书由香港食物环境卫生署出具，是产品可食用的依据。生产前先结合产品和出货方案，问清这单需不需要；配方和标签定下来后再办。'),
         ('certificate','同行的货能进内地，就能照着他的资料走吗？先别急着下单。自由销售证证明产品可在香港合法销售，要不要办，得按本次出货方案核对。'),
         ('ingredient','一项成分的可食用依据还在等，订回来的原料就可能得先放在库里。把销售地区写在配方旁边，圈出资料还没对上的那一项，先把这件事问清楚。'),
         ('ingredient','香港万物荟保健食品工厂会按你这单核对成分，把查到的情况留下记录，把风险讲明白。'),
         ('certificate','这不是唯一依据，也不能保证通关。'),
         ('certificate','没有证书不一定扣货，具体是否需要按订单核对。'),
         ('ingredient','没核对可能造成货物损失，是否需要补资料应按实际订单确认。')]
  for stage,text in texts:
   with self.subTest(stage=stage,text=text): self.assertEqual([],body_issues({'lines':[text]},[],stage))

if __name__ == '__main__': unittest.main()
