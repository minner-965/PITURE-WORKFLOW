import json
import os
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import feishu_studio as feishu
from feishu_adapter import FeishuError
from test_feishu_review import API
import store
import v2_batches


class MockTable(API):
    def __init__(self):
        super().__init__()
        self.fields = [{'field_name':'自定义备注','type':1}]

    def list_fields(self, *_):
        return self.fields

    def ensure_fields(self, token, table, definitions):
        names = {field['field_name'] for field in self.fields}
        self.fields.extend(field for field in definitions if field['field_name'] not in names)


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.native = self.root/'publishing.sqlite3'
        paths = patch.dict(os.environ, {'MIXCUT_CONTENT_NATIVE_DB':str(self.native),
                                        'MIXCUT_PIPELINE_DASHBOARD':str(self.root/'dashboard')})
        for override in (paths,patch.object(store,'DATA',self.root),patch.object(store,'RULE_FILE',self.root/'rules.json'),
                         patch.object(feishu,'DATA',self.root)):
            override.start()
            self.addCleanup(override.stop)
        (self.root/'rules.json').write_text('{"categories":[{"name":"禁用","level":"block","words":["专用阻断测试词"]}]}','utf8')
        self.db = store.connect()
        self.addCleanup(self.db.close)
        self.api = MockTable()
        self.draft = dict(id='稿号',stage='label',status='待审批',title_lines=['跨境粉剂','送印前看什么？'],
                          lines=['在送印前核对标签。'],shots=[''],estimated_seconds=35,duration=35)
        ref = {'title':'模拟对标','duration':35,'v2':{'stage':'label','kind':'spoken','source_text':'来源原文。','variants':[self.draft]}}
        self.db.execute('INSERT INTO refs VALUES(?,?,?,?)',('素材号',0,'模拟对标',json.dumps(ref,ensure_ascii=False)))
        self.db.commit()

    def call(self, name, **values):
        return feishu.dispatch(self.db,{'action':'v2-feishu-'+name,**values},adapter_factory=lambda *_: self.api)

    def enable(self):
        self.call('save',enabled=True,has_secret=True,app_id='cli_mock',table_url='https://tenant.feishu.cn/base/mocktoken?table=tblMock')

    def sync(self):
        return self.call('sync',app_secret='fixture-only')

    def get(self):
        return store.load_ref(self.db,'素材号')['v2']['variants'][0]

    def enqueue(self):
        self.enable()
        self.assertEqual(self.call('push',ref_id='素材号',variant_id='稿号')['count'],1)
        self.assertEqual(self.call('push',ref_id='素材号',variant_id='稿号')['count'],0)
        self.assertEqual(self.api.creates,0)
        self.sync()
        self.assertEqual(self.api.creates,1)

    def remote(self, when=1701800000000, **fields):
        record = self.api.rows['r1']
        record['fields'].update(fields)
        record['last_modified_by'] = {'id':'ou_mock','name':'总管'}
        record['last_modified_time'] = when

    def test_default_off_and_only_missing_fields_created(self):
        self.assertFalse(self.call('settings')['settings']['enabled'])
        self.assertFalse(self.sync()['ok'])
        self.assertEqual(len(self.api.fields),1)
        self.enqueue()
        self.assertEqual({x['field_name'] for x in self.api.fields},set(feishu.FIELDS)|{f['field_name'] for f in feishu.SUBMISSION_FIELDS}|{'自定义备注'})
        self.assertEqual(set(self.api.rows['r1']['fields']),(set(feishu.FIELDS)-{'出片电脑'})|{'来源'})

    def test_remote_edit_and_approval_preserve_exact_copy_once(self):
        self.enqueue()
        exact = '先核对瓶贴的字。\r\n  再确认销售地。 '
        self.remote(口播正文=exact,标题='瓶贴送印前，问谁？')
        self.sync()
        self.assertEqual(self.get()['lines'],self.draft['lines'])
        self.remote(口播正文=exact,标题='瓶贴送印前，问谁？',审核状态='通过')
        self.sync()
        self.sync()
        result = self.get()
        self.assertEqual(feishu.raw_text(result),{'title':'瓶贴送印前，问谁？','body':exact})
        self.assertEqual(result['approval']['reviewer'],'ou_mock')
        self.assertEqual(result['approval']['source'],'feishu')
        self.assertEqual(result['approval']['reviewed_at'],'2023-12-05T18:13:20+00:00')
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM script_pipeline_tasks').fetchone()[0],1)
        self.assertEqual(self.db.execute('SELECT enabled FROM script_pipeline_options').fetchone()[0],0)
        v2_batches.check_review(store.load_ref(self.db,'素材号'),result,store.settings(self.db))

    def test_manual_binding_cannot_override_an_approved_review(self):
        self.enqueue()
        self.remote(审核状态='通过')
        self.sync()
        ref = store.load_ref(self.db,'素材号')
        draft = ref['v2']['variants'][0]
        decision = draft['approval']
        draft['manual_binding'] = {'approval_id':decision['id'], 'text_hash':decision['text_hash']}
        draft['shots'] = ['以示意图说明送印前的标签核对。']
        cfg = store.settings(self.db)
        with self.assertRaisesRegex(ValueError,'复审记录已过期'):
            v2_batches.check_review(ref,draft,cfg)

    def test_blocked_or_empty_approval_returns_to_review(self):
        self.enqueue()
        for body in ('专用阻断测试词。','\n '):
            self.remote(审核状态='通过',口播正文=body)
            self.sync()
            self.assertEqual(self.api.rows['r1']['fields']['审核状态'],'待审核')
            self.assertTrue(self.api.rows['r1']['fields']['系统检查提示'])
            self.assertEqual(self.get()['status'],'待审批')
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM script_pipeline_tasks').fetchone()[0],0)

    def test_reopened_draft_requeues_and_cancels_previous_approval(self):
        self.enqueue()
        self.remote(审核状态='通过')
        self.sync()
        first = self.get()['approval']['id']
        self.remote(when=1701800001000,审核状态='通过',口播正文='校对稿。')
        self.sync()
        self.assertEqual(self.call('status')['jobs'][0]['state'],'通过后有改动')
        self.assertEqual(self.get()['approval']['id'],first)
        self.remote(when=1701800002000,审核状态='待审核')
        self.sync()
        self.remote(when=1701800003000,审核状态='通过')
        self.sync()
        self.assertNotEqual(self.get()['approval']['id'],first)
        self.assertEqual(self.db.execute('SELECT status FROM script_pipeline_tasks WHERE approval_id=?',(first,)).fetchone()[0],'已取消')

    def test_missing_opinion_and_rewrite_keep_same_record(self):
        self.enqueue()
        self.remote(审核状态='退回')
        with patch('v2_generation.generate') as generator:
            self.sync()
            self.assertFalse(generator.called)
            self.assertIn('请补上',self.api.rows['r1']['fields']['系统检查提示'])
            self.remote(when=1701800002000,审核状态='退回',审核意见='请把核对动作说清楚')
            revised = {**self.draft,'lines':['把瓶贴寄来，先看目标销售地的要求。'],'review':{}}
            generator.return_value = {'variants':[revised]}
            with patch('writing_model.open_writer') as writer:
                writer.return_value.metadata = {'provider':'fake'}
                self.sync()
                self.sync()
            self.assertEqual(generator.call_count,1)
            self.assertEqual(generator.call_args.kwargs['feedback'],'请把核对动作说清楚')
        self.assertEqual(self.get()['lines'],revised['lines'])
        self.assertEqual(self.api.creates,1)
        self.assertEqual(self.api.rows['r1']['fields']['版本'],'2')
        self.assertEqual(self.api.rows['r1']['fields']['审核状态'],'待审核')

    def test_readiness_errors_have_distinct_safe_messages(self):
        self.enable()
        for kind, phrase in [('auth','App Secret'),('permission','API 权限'),('table_access','文档应用'),('invalid','链接')]:
            with patch.object(self.api,'list_fields',side_effect=FeishuError(kind)):
                self.assertIn(phrase,self.call('test',app_secret='never log this')['message'])

    def test_readback_only_reads_bound_row(self):
        self.enqueue()
        result = self.call('row',variant_id='稿号',app_secret='fixture-only')
        self.assertEqual(result['record_id'],'r1')
        self.assertEqual(result['review_status'],'待审核')
        self.assertTrue(result['body_matches_local'])
        self.assertTrue(result['title_matches_local'])
        self.assertEqual(self.api.updates,0)
        self.api.rows['r1']['fields']['稿件编号']='别人稿号'
        self.assertFalse(self.call('row',variant_id='稿号',app_secret='fixture-only')['ok'])

    def test_reopening_database_does_not_duplicate_row_or_production(self):
        self.enqueue()
        self.remote(审核状态='通过')
        self.sync()
        approval = self.get()['approval']['id']
        self.db.close()
        self.db = store.connect()
        self.addCleanup(self.db.close)
        self.sync()
        self.assertEqual(self.get()['approval']['id'],approval)
        self.assertEqual(self.api.creates,1)
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM script_pipeline_tasks').fetchone()[0],1)

    def test_cover_layout_and_blank_lines_are_render_only(self):
        self.enqueue()
        text = '先核对瓶贴。\r\n\r\n 再核对销售地。 '
        title = '瓶贴送印前，问谁？'
        self.remote(审核状态='通过',标题=title,口播正文=text)
        self.sync()
        ref = store.load_ref(self.db,'素材号')
        draft = ref['v2']['variants'][0]
        with patch('v2_video.render_variant',return_value={'seconds':30}) as renderer,patch('render.require_current_voice'):
            v2_batches.render_one(self.db,ref,draft,store.settings(self.db))
        display = renderer.call_args.args[3]
        self.assertEqual(len(display['title_lines']),2)
        self.assertEqual(''.join(display['title_lines']),title)
        self.assertEqual(display['lines'],['先核对瓶贴。','再核对销售地。'])
        self.assertEqual(feishu.raw_text(self.get()),{'title':title,'body':text})

    def test_published_progress_and_douyin_receipt_write_same_row(self):
        self.enqueue()
        self.remote(审核状态='通过')
        self.sync()
        approval = self.get()['approval']['id']
        with closing(sqlite3.connect(self.native)) as db, db:
            db.execute('CREATE TABLE PublishTasks(Platform TEXT,Status TEXT,PostUrl TEXT,Error TEXT,SourceApprovalId TEXT,BatchKey TEXT)')
            db.execute("INSERT INTO PublishTasks VALUES('douyin','published','https://www.douyin.com/video/123','',?,'')",(approval,))
        self.remote(审核状态='退回',审核意见='不应再重写',口播正文='修改。')
        self.sync()
        self.assertEqual(self.get()['approval']['id'],approval)
        self.assertEqual(self.api.rows['r1']['fields']['抖音链接'],'https://www.douyin.com/video/123')
        self.assertEqual(self.api.rows['r1']['fields']['制作进度'],'已发布')

    def _rewrite_via_studio(self, *, resumed=False):
        import studio, v2_generation, script_pipeline, writing_model
        class Writer:
            metadata={'provider':'fake','model':'test'}
            def close(self):pass
        replacement=dict(self.draft,id='fresh-generated-id',title_lines=['跨境粉剂','改写新标题'],lines=['跨境粉剂先核对新标签。'],review={'level':'pass','ai':{'risk_level':'pass','issues':[]}})
        result={'kind':'spoken','stage':'label','stage_reason':'标签','variants':[replacement]}
        request={'action':'v2-rewrite','ref_id':'素材号','variant_id':'稿号','rev':store.load_ref(self.db,'素材号')['rev']}
        with patch.object(writing_model,'open_writer',return_value=Writer()), patch.object(v2_generation,'generate',return_value=result), \
             patch.object(v2_batches,'check_scope'), patch.object(script_pipeline,'refresh'), patch.object(studio,'state',return_value={}):
            studio.dispatch(self.db,request,None,resumed=resumed)

    def test_unlinked_rewrite_auto_registers_same_id(self):
        self.enable();self._rewrite_via_studio()
        row=self.db.execute('select draft_id,record_id from feishu_review_jobs').fetchall()
        self.assertEqual([tuple(x) for x in row],[('稿号',None)])
        self.assertEqual(self.get()['lines'],['跨境粉剂先核对新标签。'])
        self.sync();self.assertEqual(self.api.creates,1)

    def test_linked_rewrite_reuses_original_row(self):
        self.enqueue();self._rewrite_via_studio(resumed=True)
        self.assertEqual(self.db.execute('select count(*) from feishu_review_jobs').fetchone()[0],1)
        self.sync();self.assertEqual(self.api.creates,1)
        self.assertEqual(self.api.rows['r1']['fields']['口播正文'],'跨境粉剂先核对新标签。')

    def test_disabled_rewrite_does_not_enqueue(self):
        self._rewrite_via_studio()
        exists=self.db.execute("select 1 from sqlite_master where type='table' and name='feishu_review_jobs'").fetchone()
        self.assertFalse(exists and self.db.execute('select count(*) from feishu_review_jobs').fetchone()[0])

    def test_write_wait_resume_auto_registers_rewrite(self):
        import studio, v2_generation, script_pipeline, writing_model
        from writing_model import WritingWaitError
        self.enable()
        class Writer:
            metadata={'provider':'fake','model':'test'}
            def close(self):pass
        replacement=dict(self.draft,id='temporary',title_lines=['跨境粉剂','新标题'],lines=['跨境粉剂核对标签。'],review={'level':'pass','ai':{'risk_level':'pass','issues':[]}})
        result={'kind':'spoken','stage':'label','stage_reason':'标签','variants':[replacement]}
        request={'action':'v2-rewrite','ref_id':'素材号','variant_id':'稿号','rev':store.load_ref(self.db,'素材号')['rev']}
        with patch.object(writing_model,'open_writer',side_effect=[WritingWaitError('等待写作'),Writer()]), patch.object(v2_generation,'generate',return_value=result), \
             patch.object(v2_batches,'check_scope'), patch.object(script_pipeline,'refresh'), patch.object(studio,'state',return_value={}):
            queued=studio.dispatch(self.db,request,None)
            self.assertEqual(queued['status'],'waiting')
            self.db.execute("update writing_jobs set next_at=0");self.db.commit()
            resumed=studio.dispatch(self.db,{'action':'v2-writing-resume'},None)
            self.assertEqual(resumed['status'],'finished')
        self.assertEqual(self.db.execute('select draft_id from feishu_review_jobs').fetchone()[0],'稿号')
        self.sync();self.assertEqual(self.api.creates,1)

    def test_batch_generate_registers_all_three_once(self):
        import studio, v2_generation, script_pipeline, writing_model
        self.enable()
        class Writer:
            metadata={'provider':'fake','model':'test'}
            def close(self):pass
        generated=[dict(self.draft,id='new'+str(i),title_lines=['跨境粉剂',f'问题{i}'],lines=[f'跨境粉剂核对标签{i}。'],review={'level':'pass','ai':{'risk_level':'pass','issues':[]}}) for i in range(3)]
        result={'kind':'spoken','stage':'label','stage_reason':'标签','variants':generated}
        request={'action':'v2-generate','ref_id':'素材号','rev':0,'count':3,'replace':True}
        with patch.object(writing_model,'open_writer',return_value=Writer()), patch.object(v2_generation,'generate',return_value=result), \
             patch.object(v2_batches,'check_scope'), patch.object(script_pipeline,'refresh'), patch.object(studio,'state',return_value={}):
            studio.dispatch(self.db,request,None)
        self.assertEqual({r[0] for r in self.db.execute('select draft_id from feishu_review_jobs')},{'new0','new1','new2'})

    def test_rewrite_cannot_replace_published_or_inflight_draft(self):
        import studio, writing_model
        request={'action':'v2-rewrite','ref_id':'素材号','variant_id':'稿号','rev':0}
        with patch.object(v2_batches,'check_scope'),patch.object(feishu,'payload',return_value={'frozen':True}), \
             patch.object(writing_model,'open_writer') as writer:
            with self.assertRaisesRegex(ValueError,'已发布或正在提交'):
                studio.dispatch(self.db,request,None)
            writer.assert_not_called()
        self.assertEqual(self.get()['lines'],self.draft['lines'])


if __name__=='__main__':
    unittest.main()
