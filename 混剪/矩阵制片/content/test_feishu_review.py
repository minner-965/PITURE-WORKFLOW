import copy,sqlite3,unittest
import feishu_review as f

class FakeError(Exception):
 def __init__(self,kind):self.kind=kind;super().__init__('授权失效')
class API:
 def __init__(self):self.rows={};self.creates=0;self.updates=0;self.error=None;self.fail_update=False
 def list_records(self,*a):
  if self.error:raise FakeError(self.error)
  return copy.deepcopy(list(self.rows.values()))
 def get_record(self,a,b,rid):
  if rid not in self.rows:raise FakeError('not_found')
  return copy.deepcopy(self.rows[rid])
 def create_record(self,a,b,fields,client_token):
  self.creates+=1;r={'record_id':'r1','fields':copy.deepcopy(fields),'last_modified_by':'bot'};self.rows['r1']=r;return r
 def update_record(self,a,b,rid,fields):
  if self.fail_update:self.fail_update=False;raise FakeError('transient')
  self.updates+=1;self.rows[rid]['fields'].update(copy.deepcopy(fields));self.rows[rid]['last_modified_by']='bot';return self.rows[rid]

class ReviewTests(unittest.TestCase):
 def setUp(self):
  self.db=sqlite3.connect(':memory:');self.api=API();self.cfg={'enabled':True,'app_token':'a','table_id':'t','reviewers':['reviewer']};self.draft={'id':'d1','ref_id':'ref','title':'题目','body':'正文。'};self.calls=[]
  self.cb={'local':lambda id:copy.deepcopy(self.draft),'approve':self.approve,'rewrite':self.rewrite,'resolve_remote':self.remote,'withdraw':self.withdraw}
  f.enqueue(self.db,'d1',copy.deepcopy(self.draft))
 def tearDown(self):self.db.close()
 def approve(self,id,title,body,reviewer,at,expected_local,*,operation_id):self.calls.append(('approved',operation_id));self.draft.update(title=title,body=body)
 def rewrite(self,id,opinion,expected_local,*,operation_id):self.calls.append(('rewrite',operation_id));self.draft.update(title='新题',body='新文。');return copy.deepcopy(self.draft)
 def withdraw(self,id,reason,reviewer,at,expected_local,*,operation_id):
  self.calls.append(('abandoned',reason,reviewer,at,operation_id));outcome={'published':bool(self.draft.get('published'))};self.draft=None;return outcome
 def remote(self,id,title,body,expected_local,*,operation_id):self.calls.append(('resolve',operation_id));self.draft.update(title=title,body=body)
 def sync(self):return f.sync(self.db,self.api,self.cfg,self.cb)
 def edit(self,**fields):self.api.rows['r1']['fields'].update(fields);self.api.rows['r1']['last_modified_by']='reviewer';self.api.rows['r1']['last_modified_time']=10
 def test_idempotent_create_and_approval(self):
  self.sync();self.sync();self.assertEqual(self.api.creates,1);self.edit(审核状态='通过',口播正文='修改过。');self.sync();self.sync();self.assertEqual([x[0] for x in self.calls],['approved']);self.assertEqual(self.draft['body'],'修改过。')
 def test_local_and_remote_conflict_and_resolution(self):
  self.sync();self.draft['body']='本地。';self.edit(口播正文='飞书。');self.sync();self.assertEqual(f.status(self.db)[0]['state'],'冲突');f.resolve(self.db,'d1','local',self.cb);self.sync();self.assertEqual(self.api.rows['r1']['fields']['口播正文'],'本地。')
 def test_remote_conflict_resolve_remote(self):
  self.sync();self.draft['body']='本地。';self.edit(口播正文='飞书。');self.sync();f.resolve(self.db,'d1','remote',self.cb);self.assertEqual(self.draft['body'],'飞书。')
 def test_inflight_edit_blocks_all_actions(self):
  self.sync();f.set_editing(self.db,'d1');self.edit(审核状态='通过');self.sync();self.assertFalse(self.calls)
 def test_reject_rewrite_same_record_retries_network(self):
  self.sync();self.edit(审核状态='退回',审核意见='请改');self.api.fail_update=True
  with self.assertRaises(FakeError):self.sync()
  self.assertEqual(f.status(self.db)[0]['state'],'待推送重写');self.sync();self.assertEqual(self.api.creates,1);self.assertEqual(self.api.rows['r1']['fields']['版本'],'2');self.assertEqual([x[0] for x in self.calls],['rewrite'])
 def test_tombstone_no_recreate(self):
  self.sync();self.api.rows.clear();self.sync();self.sync();self.assertEqual(self.api.creates,1);self.assertEqual(f.status(self.db)[0]['state'],'已删除')
 def test_auth_warnings_deduplicate(self):
  self.api.error='auth'
  for _ in range(2):
   with self.assertRaises(FakeError):self.sync()
  self.assertEqual(self.db.execute("select count(*) from feishu_review_events where kind='sync_auth'").fetchone()[0],1)
 def test_review_requires_allowlist(self):
  self.sync();self.api.rows['r1']['fields']['审核状态']='通过';self.api.rows['r1']['last_modified_by']='outsider';self.sync();self.assertFalse(self.calls);self.assertIn('允许名单',f.status(self.db)[0]['error'])
 def test_disabled_no_api(self):
  self.api.error='auth';self.cfg['enabled']=False;self.assertTrue(self.sync()['disabled'])
 def test_enqueue_can_join_caller_transaction(self):
  f.init(self.db);self.db.execute('BEGIN');x={'id':'d2','ref_id':'ref','title':'二','body':'二。'};f.enqueue(self.db,'d2',x,commit=False);self.db.rollback();self.assertIsNone(self.db.execute("select draft_id from feishu_review_jobs where draft_id='d2'").fetchone())
 def test_empty_allowlist_accepts_table_permission(self):
  self.cfg['reviewers']=[];self.sync();self.edit(审核状态='通过');self.sync();self.assertEqual(len(self.calls),1)
 def test_editing_remote_pending_is_not_fetched_or_conflicted(self):
  self.sync();self.edit(口播正文='编辑中。');self.sync();self.assertEqual(f.status(self.db)[0]['state'],'待审核');self.assertEqual(self.draft['body'],'正文。');self.assertFalse(self.calls)
 def test_no_progress_change_no_write(self):
  self.sync();self.sync();self.assertEqual(self.api.updates,0);self.draft['progress']='配音';self.sync();self.assertEqual(self.api.updates,1);self.sync();self.assertEqual(self.api.updates,1)
 def test_approval_and_local_edit_conflict(self):
  self.sync();self.draft['body']='本地新内容';self.edit(审核状态='通过');self.sync();self.assertFalse(self.calls);self.assertEqual(f.status(self.db)[0]['state'],'冲突')
 def test_approved_changes_require_reopening_then_approval(self):
  self.sync();self.edit(审核状态='通过');self.sync()
  self.edit(口播正文='通过后改。');self.sync();self.assertEqual(f.status(self.db)[0]['state'],'通过后有改动');self.assertEqual(self.draft['body'],'正文。')
  self.edit(审核状态='待审核');self.sync();self.assertEqual(f.status(self.db)[0]['state'],'待重新审核');self.assertEqual(len(self.calls),1)
  self.edit(审核状态='通过');self.sync();self.assertEqual(self.draft['body'],'通过后改。');self.assertEqual(len(self.calls),2)
 def test_uncertain_create_adopts_same_record(self):
  self.sync();self.db.execute("update feishu_review_jobs set record_id=null,state='待同步'");self.db.commit();self.sync();self.assertEqual(self.api.creates,1)
 def test_empty_idempotent_duplicate_enqueue(self):
  self.assertFalse(f.enqueue(self.db,'d1',copy.deepcopy(self.draft)));self.assertEqual(len(f.status(self.db)),1)
 def test_missing_reviewer_fails_closed_even_empty_allowlist(self):
  self.cfg['reviewers']=[];self.sync();self.edit(审核状态='通过');self.api.rows['r1']['last_modified_by']='';self.sync();self.assertFalse(self.calls);self.assertIn('审核人身份',f.status(self.db)[0]['error'])
 def test_published_never_reapproves_or_rewrites(self):
  self.sync();self.draft['published']=True;self.edit(审核状态='退回',审核意见='重写');self.sync();self.assertFalse(self.calls);self.assertEqual(f.status(self.db)[0]['state'],'已发布')
 def test_remote_changed_between_list_and_write_conflicts(self):
  self.sync();self.draft['body']='本地。';original=self.api.get_record
  def changed(a,b,rid):
   self.api.rows[rid]['fields']['口播正文']='别人新改。';self.api.rows[rid]['last_modified_time']=20;return original(a,b,rid)
  self.api.get_record=changed;self.sync();self.assertEqual(f.status(self.db)[0]['state'],'冲突');self.assertEqual(self.api.rows['r1']['fields']['口播正文'],'别人新改。')
 def test_abandon_without_opinion_and_retries_only_the_projection(self):
  self.sync();self.edit(审核状态='放弃');self.api.fail_update=True
  with self.assertRaises(FakeError):self.sync()
  self.assertEqual(f.status(self.db)[0]['state'],'待回填放弃')
  self.sync();self.sync()
  fields=self.api.rows['r1']['fields']
  self.assertEqual((fields['审核状态'],fields['制作进度'],fields['版本']),('放弃','已放弃','1'))
  self.assertEqual([call[:3] for call in self.calls],[('abandoned','飞书放弃','reviewer')])
  self.edit(审核状态='退回',标题='手改的标题',口播正文='手改的正文',审核意见='请改第一句')
  self.sync();self.assertEqual(len(self.calls),1);self.assertEqual(fields['标题'],'手改的标题');self.assertEqual(fields['口播正文'],'手改的正文')
 def test_return_with_whole_draft_rejection_abandons_without_rewriting(self):
  self.sync();self.edit(审核状态='退回',审核意见='不用这个文案。');self.sync()
  self.assertEqual([call[:2] for call in self.calls],[('abandoned','不用这个文案。')])
  fields=self.api.rows['r1']['fields']
  self.assertEqual(fields['系统检查提示'],f.ABANDON_HINT)
  self.assertEqual((fields['审核状态'],fields['制作进度'],fields['版本']),('退回','已放弃','1'))
 def test_approved_draft_can_be_abandoned_and_published_needs_attention(self):
  self.sync();self.edit(审核状态='通过');self.sync()
  self.draft['published']=True;self.edit(审核状态='放弃',审核意见='主题不采纳',抖音链接='https://example.org/old')
  self.sync();self.assertEqual([call[0] for call in self.calls],['approved','abandoned'])
  fields=self.api.rows['r1']['fields'];self.assertEqual(fields['抖音链接'],'https://example.org/old')
  self.assertEqual(fields['失败原因'],'已发布，需人工处理');self.assertEqual(fields['制作进度'],'已放弃')
  self.assertIn('已发布，需人工处理',f.notices(self.db)[0]['message'])
 def test_abandonment_respects_reviewer_allowlist(self):
  self.sync();self.edit(审核状态='放弃');self.api.rows['r1']['last_modified_by']='outside';self.sync()
  self.assertFalse(self.calls);self.assertIn('允许名单',f.status(self.db)[0]['error'])
 def test_pending_submission_retains_original_decision_until_reconciled(self):
  self.sync();self.edit(审核状态='放弃',审核意见='主题不采纳')
  original=self.cb['withdraw'];pending=True
  def wait_or_withdraw(*args,**kwargs):
   return {'frozen':True,'withdrawn':False} if pending else original(*args,**kwargs)
  self.cb['withdraw']=wait_or_withdraw;self.sync()
  self.assertEqual(f.status(self.db)[0]['state'],'待核对放弃')
  self.assertIn('结果待核对',f.abandonment_attention(self.db)[0]['reason'])
  self.assertNotEqual(self.api.rows['r1']['fields']['制作进度'],'已放弃')
  self.draft['published']=True;pending=False;self.sync()
  self.assertEqual(f.abandonment_attention(self.db)[0]['reason'],'已发布，需人工处理')
  self.assertEqual(self.api.rows['r1']['fields']['制作进度'],'已放弃')
  self.assertEqual(self.calls[0][1:3],('主题不采纳','reviewer'))
 def test_abandon_only_while_desktop_closed_does_not_approve_or_create(self):
  self.sync()
  self.edit(审核状态='放弃')
  self.api.rows['r2']={'record_id':'r2','fields':{'稿件编号':'d2','审核状态':'通过'},
                       'last_modified_by':'reviewer','last_modified_time':10}
  f.enqueue(self.db,'d2',{'id':'d2','ref_id':'ref','title':'另一稿','body':'正文'})
  f.set_editing(self.db,'d1')
  self.cfg['abandonments_only']=True
  result=self.sync()['abandonment']
  self.assertEqual([x['draft_id'] for x in result['matched']],['d1'])
  self.assertEqual([x[0] for x in self.calls],['abandoned'])
  self.assertEqual(self.api.creates,1)

 def test_abandon_only_recovers_binding_for_an_existing_local_task(self):
  self.sync()
  self.db.execute("DELETE FROM feishu_review_jobs WHERE draft_id='d1'")
  self.db.commit()
  self.cb['unlinked']=self.cb['local']
  self.edit(审核状态='放弃')
  self.cfg['abandonments_only']=True
  result=self.sync()['abandonment']
  self.assertEqual([x['result'] for x in result['matched']],['已放弃'])
  self.assertEqual(f.status(self.db)[0]['record_id'],'r1')

 def test_abandonment_recognizes_full_verdicts_and_keeps_specific_edits(self):
  for opinion in ('不采纳','不用这个文案','放弃','这个主题不要','主题不采纳','不用这篇文案，和本周排期不符'):
   self.assertEqual(f.review_action('退回',opinion),'放弃',opinion)
  for opinion in ('这一句不采纳，请换成核对配料表','开头不用这个案例','标题改短一点','不要这句开场白','不用这个文案，标题改成一句问话'):
   self.assertEqual(f.review_action('退回',opinion),'退回',opinion)
if __name__=='__main__':unittest.main()
