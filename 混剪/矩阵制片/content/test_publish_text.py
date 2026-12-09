import json,sqlite3,tempfile,unittest,sys
from pathlib import Path
from unittest.mock import patch
import publish_text as p
import v2_batches
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
import delivery

class PublishTextTests(unittest.TestCase):
 def setUp(self):
  self.cfg={'brand':{'name':'测试工厂'},'rules':{'categories':[{'name':'禁用词','level':'block','words':['绝对有效']} ]}}
  self.variant={'title_lines':['生产前','核对配方'], 'lines':['老板先核对配方。','工厂再确认生产安排。'], 'stage':'ingredient'}
 def candidate(self):
  return {'title':'生产前怎样核对配方？','description':'生产准备要先把配方逐项核准，再由工厂确认生产安排。先弄清需要核对的配方，接下来就知道该如何和工厂确认。','hashtags':['生产前核对','配方','生产安排']}

 def write_copy(self, lines=None, issues=None):
  model=unittest.mock.Mock(); keys=['title','d1','d2','t1','t2','t3']
  refs={k:[i] for k,i in zip(keys,[1,1,2,1,1,2])}
  verdict={k:{'supported':True,'readable':True,'reason':''} for k in keys}
  model.ask.side_effect=[self.candidate(),refs,verdict]
  return model

 def test_hash_independent_and_changed_copy_rejected(self):
  script=v2_batches.script_hash(self.variant)
  x=p.for_variant(self.variant,self.cfg,self.write_copy())
  self.variant['publish_text']=x
  self.assertEqual(script,v2_batches.script_hash(self.variant))
  fields=self.candidate()
  y=p.edit(self.variant,self.cfg,'核对配方要问什么？',fields['description'],fields['hashtags'])
  self.assertNotEqual(x['sha256'],y['sha256']);self.assertEqual(script,v2_batches.script_hash(self.variant))
  y['title']='未保存。';self.assertRaises(ValueError,p.validate,y,self.cfg,script)

 def test_rules_recheck_and_no_fixed_fallback(self):
  x=p.for_variant(self.variant,self.cfg,self.write_copy())
  changed={'brand':self.cfg['brand'],'rules':{'categories':[{'name':'新增禁用','level':'block','words':['核对']} ]}}
  self.assertRaises(ValueError,p.validate,x,changed,v2_batches.script_hash(self.variant))
  model=unittest.mock.Mock();model.ask.side_effect=[self.candidate(),self.candidate()]
  with self.assertRaisesRegex(ValueError,'待处理'):
   p.for_variant(self.variant,changed,model)
  self.assertEqual(model.ask.call_count,2)

 def test_article_only_uses_full_narration(self):
  model=self.write_copy()
  script='# 标题\n## 原文要点\n绝对有效\n## 可直接拍的口播稿\n老板先核对配方。\n工厂再确认生产安排。\n## 来源\n其他内容'
  x=p.from_article(script,self.cfg,model=model)
  prompt=model.ask.call_args_list[0].args[0]
  self.assertIn('老板先核对配方',prompt)
  self.assertIn('工厂再确认生产安排',prompt)
  narration=prompt.rsplit('\n',1)[-1]
  self.assertNotIn('绝对有效',narration)
  self.assertIn('绝对有效',prompt)
  self.assertNotIn('其他内容',prompt)
  self.assertEqual(x['hashtags'],self.candidate()['hashtags'])
  self.assertEqual(p.limit_title('一二三',2),'一二')

 def test_independent_review_requires_each_sentence_and_topic(self):
  model=unittest.mock.Mock();bad={'title':[1],'d1':[1],'d2':[2],'t1':[1]}
  model.ask.side_effect=[self.candidate(),bad,self.candidate(),bad]
  with self.assertRaisesRegex(ValueError,'t2'):
   p.for_variant(self.variant,self.cfg,model)
  x=p.for_variant(self.variant,self.cfg,self.write_copy())
  self.assertEqual(x['evidence']['d2']['source'],[self.variant['lines'][1]])

 def test_examples_exclude_exact_source_identity(self):
  for example in p.EXAMPLES:
   shown=p.examples_for(example['source_hash'])
   self.assertEqual(len(shown),2)
   self.assertNotIn(example['title'],[v['title'] for v in shown])
  self.assertEqual(len(p.examples_for('different')),3)

 def test_invalid_line_and_semantic_rejection(self):
  model=self.write_copy();candidate,refs,verdict=list(model.ask.side_effect)
  refs['d1']=[99];model.ask.side_effect=[candidate,refs,candidate,refs]
  with self.assertRaisesRegex(ValueError,'d1.*行号'):p.for_variant(self.variant,self.cfg,model)
  model=self.write_copy();candidate,refs,verdict=list(model.ask.side_effect)
  verdict['t2']={'supported':False,'readable':True,'reason':'不相关'}
  model.ask.side_effect=[candidate,refs,verdict,candidate,refs,verdict]
  with self.assertRaisesRegex(ValueError,'t2.*不相关'):p.for_variant(self.variant,self.cfg,model)

 def test_generic_and_sentence_count_rejected(self):
  for desc in ('这是一句很长的描述' * 6, '欢迎咨询。' * 9):
   candidate=self.candidate();candidate['description']=desc
   model=unittest.mock.Mock();model.ask.side_effect=[candidate,candidate]
   with self.assertRaises(ValueError):p.for_variant(self.variant,self.cfg,model)

 def test_issuer_and_acceptance_roles_cannot_be_swapped(self):
  candidate=self.candidate()
  candidate['description']='替代文件由谁签发需要弄清楚。拿到文件后先问签发人是否认可，再问收件方这份文件在哪一批货可以用。'
  model=unittest.mock.Mock()
  model.ask.side_effect=[candidate,candidate]
  with self.assertRaisesRegex(ValueError,'签发方写成认可方'):
   p.create('替代文件怎么核对？',['拿到文件先问谁签发，再问收件方认不认。'],self.cfg,'source',model)
  self.assertEqual(model.ask.call_count,2)

 def test_unproven_shipment_block_is_not_a_summary(self):
  candidate=self.candidate()
  candidate['description']='原来的产地证明一时拿不到，货物无法继续发货。拿好替代文件，再核对收件方能否接受和对应的货物批次。'
  model=unittest.mock.Mock()
  model.ask.side_effect=[candidate,candidate]
  with self.assertRaisesRegex(ValueError,'口播没有这个结论'):
   p.create('替代文件怎么核对？',['原件取不到，先问收件方能否接受替代文件。'],self.cfg,'source',model)

 def test_evidence_cites_the_actual_replacement_and_both_roles(self):
  numbered={1:'缺了产地证明，先问谁？',2:'一批日本酒水的产地证拿不到，讨论的人提出换一家机构出证。',3:'先问谁签发，再问收件方认不认。'}
  self.assertEqual(p.evidence_lines('替代文件',[1],numbered),[2])
  self.assertEqual(p.evidence_lines('拿不到产地证，先问谁签发再问收件方认不认。',[3],numbered),[1,3])
  self.assertEqual(p.evidence_lines('一批日本酒水缺了产地证明，先问谁签发再问收件方认不认。',[1,3],numbered),[2,3])

 def test_evidence_keeps_form_and_action(self):
  numbered={1:'准备做一款跨境粉剂吗？',2:'先问目标跨境平台接不接受这个成分。'}
  self.assertEqual(p.evidence_lines('跨境粉剂定配方前该核对什么？',[2],numbered),[1,2])
  with self.assertRaisesRegex(ValueError,'口播未提到这一剂型'):
   p.evidence_lines('跨境硬胶囊定配方前该核对什么？',[2],numbered)

 def test_refresh_protects_manual_published_and_changed(self):
  old=p.bind(self.candidate(),'source',self.cfg,'自动生成')
  old['policy']='完整口播发布资料-v1'
  self.assertTrue(p.should_refresh(old))
  self.assertFalse(p.should_refresh(old,published=True))
  manual=dict(old,origin=p.MANUAL)
  self.assertFalse(p.should_refresh(manual))
  changed=dict(old,title='人工修改。')
  self.assertFalse(p.should_refresh(changed))
  self.assertFalse(p.should_refresh({'origin':'自动生成','policy':'完整口播发布资料-v1'}))

 def test_handoff_sidecar_and_hash(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);src=root/'input.mp4';src.write_bytes(b'test-video');db=delivery.open_ledger(root/'ledger.sqlite3');copy=p.for_variant(self.variant,self.cfg,self.write_copy())
   with patch('render.require_current_voice',return_value={}),patch.object(delivery,'OUTBOX',root/'out'),patch.object(delivery,'check_film'):
    voice_proof={'sha256':delivery.digest(src)}
    delivery.handoff(db,'factory','sample:1',src,'x.mp4',publish_text=copy,voice_proof=voice_proof)
    side=root/'out/01-工厂混剪/x.mp4.publish.json';obj=json.loads(side.read_text('utf8'))
    self.assertEqual(obj['video_sha256'],delivery.digest(src));self.assertEqual(obj['publish_text']['sha256'],copy['sha256'])
    self.assertEqual(delivery.handoff(db,'factory','sample:1',src,'x.mp4',publish_text=copy,voice_proof=voice_proof),0)
   db.close()

 def test_unproved_factory_delivery_and_queued_recheck_rejected(self):
  import inbox_copy
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);src=root/'film.mp4';src.write_bytes(b'film');sha=delivery.digest(src)
   db=delivery.open_ledger(root/'ledger.sqlite3')
   try:
    with self.assertRaisesRegex(ValueError,'需重做'):
     delivery.handoff(db,'factory','content:b:0',src,'x.mp4')
    proof={'schema':1,'channel':'factory','source_id':'content:b:0','approval_id':'a','video_sha256':sha,'publish_text':{}}
    src.with_name(src.name+'.publish.json').write_text(json.dumps(proof),encoding='utf8')
    item={'approval_id':'a','film':{'sha256':sha,'quality_check':{'passed':True,'sha256':sha}}}
    fake=type('DB',(),{'execute':lambda self,*args:type('Cursor',(),{'fetchone':lambda self:None})()})()
    with patch.object(inbox_copy,'settings',return_value={}),patch.object(v2_batches,'load_batch',return_value={'items':[item]}), \
         patch.object(v2_batches,'approved',return_value=(None,{}, {'id':'a'})), patch('store.require_enabled_voice'):
     with self.assertRaisesRegex(ValueError,'需重做'):inbox_copy.prepare(fake,src,sha,'factory',check_only=True)
   finally:db.close()

if __name__=='__main__':unittest.main()

