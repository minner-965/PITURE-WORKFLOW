import unittest
from unittest.mock import Mock, patch

from test_feishu_studio import IntegrationTests
from feishu_submission_checks import inspect_submission


class SubmissionTests(unittest.TestCase):
    def setUp(self):
        fixture = IntegrationTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.fixture = fixture
        self.db, self.api = fixture.db, fixture.api
        fixture.call('save',enabled=True,has_secret=True,app_id='cli_mock',
                     table_url='https://tenant.feishu.cn/base/mocktoken?table=tblMock',
                     reviewer_ids=['ou_manager','ou_author'])

    def put(self, record_id, title, body, *, kind='工厂口播'):
        self.api.rows[record_id] = dict(
            record_id=record_id, created_by={'id':'ou_author','name':'测试投稿人'},
            last_modified_by={'id':'ou_author'},last_modified_time=1701800000000,
            fields={'标题':title,'口播正文':body,'类型':kind,'审核状态':'待审核'})

    def edit(self, record_id, actor, **changes):
        row = self.api.rows[record_id]
        row['fields'].update(changes)
        row['last_modified_by'] = {'id':actor}
        row['last_modified_time'] += 1000

    def sync(self):
        def checked(*args,**kwargs):
            return {**inspect_submission(*args,**kwargs),'checks_complete':True}
        with patch('feishu_submission_checks.analyze_submission',side_effect=checked):
            result = self.fixture.sync()
        self.assertTrue(result['ok'],result.get('notices'))
        return result

    def test_real_identity_shape_self_approval_and_management_flow(self):
        self.put('row1','标签打样怎么核对？','送印前核对瓶身标签上的批次号。')
        self.put('row2','跨境仓号怎么填？','专用阻断测试词。先和仓库核对仓号。')
        self.sync()
        self.sync()
        rows=[self.api.rows[i]['fields'] for i in ('row1','row2')]
        self.assertEqual([r['来源'] for r in rows],['同事','同事'])
        self.assertIn('专用阻断测试词',rows[1]['自动检查'])
        self.assertEqual(self.db.execute('SELECT count(*) FROM feishu_review_jobs').fetchone()[0],2)
        self.edit('row1','ou_author',审核状态='通过')
        self.sync()
        self.assertEqual(rows[0]['审核状态'],'待审核')
        self.assertIn('投稿人不能审核自己的稿件',rows[0]['自动检查'])
        self.edit('row1','ou_manager',审核状态='通过')
        self.sync()
        self.assertEqual(self.db.execute('SELECT status FROM script_pipeline_tasks').fetchone()[0],'排队')
        writer=Mock()
        writer.ask.return_value={'title':'跨境仓号怎么填？','body':'先向收货仓核对入仓单的仓号。','reason':''}
        self.edit('row2','ou_manager',审核状态='退回',审核意见='删除第一句，把第二句说具体。')
        with patch('writing_model.open_writer',return_value=writer):
            self.sync()
        self.assertEqual(rows[1]['审核状态'],'待审核')
        self.assertEqual(rows[1]['口播正文'],'先向收货仓核对入仓单的仓号。')
        self.assertEqual(rows[1]['版本'],'2')
        for record_id in ('row1','row2'):
            self.edit(record_id,'ou_manager',审核状态='放弃')
        self.sync()
        self.assertEqual(self.db.execute('SELECT status FROM script_pipeline_tasks').fetchone()[0],'已放弃')
        self.assertEqual([r['制作进度'] for r in rows],['已放弃','已放弃'])
        self.assertEqual(self.db.execute("SELECT enabled FROM script_pipeline_options").fetchone()[0],0)

    def test_science_stays_out_of_the_review_queue(self):
        self.put('row88','科普示例','原文保留。',kind='公众号科普')
        self.sync()
        self.assertEqual(self.api.rows['row88']['fields']['自动检查'],'科普不走飞书审核')
        self.assertEqual(self.api.rows['row88']['fields']['口播正文'],'原文保留。')
        self.assertEqual(self.db.execute('SELECT count(*) FROM feishu_review_jobs').fetchone()[0],0)

    def test_duplicate_stays_out_of_queue_then_same_row_resubmits(self):
        self.put('row1','撞稿','在送印前核对标签。')
        self.sync()
        fields = self.api.rows['row1']['fields']
        ident = fields['稿件编号']
        self.assertEqual(fields['审核状态'],'退回')
        self.assertIn('正文完全相同',fields['自动检查'])
        self.edit('row1','ou_manager',审核状态='通过')
        self.sync()
        self.assertEqual(fields['审核状态'],'退回')
        self.assertEqual(self.db.execute('SELECT count(*) FROM script_pipeline_tasks').fetchone()[0],0)
        self.edit('row1','ou_author',审核状态='待审核',口播正文='质检取样时先核对样品留存标签。')
        self.sync()
        self.assertEqual(fields['稿件编号'],ident)
        self.assertEqual(fields['审核状态'],'待审核')
        self.assertEqual(self.db.execute('SELECT count(*) FROM feishu_review_jobs').fetchone()[0],1)
