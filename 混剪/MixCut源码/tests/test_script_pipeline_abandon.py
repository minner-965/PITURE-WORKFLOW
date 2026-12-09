import copy
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src/MixCut/Resources/Brand'))
import script_pipeline as pipeline
import feishu_studio as studio
import v2_batches
import inbox_copy
import feishu_review as review


class AbandonTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.db.row_factory=sqlite3.Row
        pipeline.ensure(self.db)
        self.db.commit()
        self.ref={'id':'r','rev':1,'title':'标题','v2':{'variants':[{'id':'v','title_lines':['标题'],
            'lines':['正文'],'status':'已通过','approval':{'id':'a'}}]}}

    def tearDown(self):self.db.close()

    def insert_task(self, status='排队', batch=None):
        self.db.execute("INSERT INTO script_pipeline_tasks(task_id,ref_id,variant_id,approval_id,text_hash,title,status,batch_id,created_at,updated_at) VALUES('t','r','v','a','h','标题',?,?,?,?)",(status,batch,'now','now'))
        self.db.commit()

    def withdraw(self, states=(), save=None):
        # The fake save commits exactly as store.save_ref does.
        save=save or (lambda db,ref: db.commit())
        with patch.object(studio,'load_ref',side_effect=lambda db,key:copy.deepcopy(self.ref)), \
             patch.object(studio,'native_state',return_value=list(states)), \
             patch.object(studio,'save_ref',side_effect=save):
            return studio.withdraw_variant(self.db,'r','v','放弃原因','reviewer','time',operation_id='op')

    def test_abandon_queued_guards_all_paths(self):
        self.insert_task(batch='b')
        result=self.withdraw()
        self.assertTrue(result['withdrawn'])
        row=self.db.execute('SELECT status,retraction_pending FROM script_pipeline_tasks').fetchone()
        self.assertEqual(tuple(row),('已放弃',1))
        with self.assertRaises(ValueError):pipeline._set(self.db,'t',status='排队')
        with self.assertRaises(ValueError):pipeline.action(self.db,'t','retry')
        with self.assertRaises(ValueError):pipeline.action(self.db,'t','cancel')
        with self.assertRaises(ValueError):pipeline.enqueue(self.db,self.ref,self.ref['v2']['variants'][0])
        with self.assertRaises(ValueError):v2_batches.approved(self.db,{'ref_id':'r','variant_id':'v'}, {})
        with self.assertRaises(ValueError):inbox_copy.require_active_approval(self.db,'a')

    def test_pending_stops_local_queue_but_leaves_remote_for_reconciliation(self):
        self.insert_task('已送收件','b')
        result=self.withdraw([('douyin','submitted_pending','','')])
        self.assertTrue(result['frozen']);self.assertFalse(result['withdrawn'])
        self.assertEqual(self.db.execute('SELECT status FROM script_pipeline_tasks').fetchone()[0],'已放弃')
        state=studio.production_status(self.db,'r','v','a')
        self.assertEqual(state['progress'],'已放弃')

    def test_no_queued_task_leaves_durable_tombstone(self):
        self.withdraw()
        with self.assertRaises(ValueError):pipeline.enqueue(self.db,self.ref,self.ref['v2']['variants'][0])
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM script_pipeline_abandoned').fetchone()[0],1)

    def test_published_keeps_historical_flag(self):
        self.insert_task('已送收件','b')
        result=self.withdraw([('douyin','published','https://example.com/post','')])
        self.assertTrue(result['withdrawn']);self.assertTrue(result['published'])
        self.assertEqual(self.db.execute('SELECT status FROM script_pipeline_tasks').fetchone()[0],'已发布')

    def test_transaction_rolls_back_tombstone_on_save_failure(self):
        self.insert_task(batch='b')
        def fail(db,ref):raise ValueError('save failed')
        with self.assertRaisesRegex(ValueError,'save failed'):self.withdraw(save=fail)
        self.assertEqual(self.db.execute('SELECT status FROM script_pipeline_tasks').fetchone()[0],'排队')
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM script_pipeline_abandoned').fetchone()[0],0)

    def test_claim_persists_after_cell_is_cleared_and_rechecks_abandonment(self):
        record = {'record_id':'recTest','fields':{'稿件编号':'v','标题':'标题','口播正文':'正文','审核状态':'通过'}}
        binding_hash = review._content_hash(review._remote_content(record))
        review.init(self.db)
        self.db.execute("""INSERT INTO feishu_review_jobs(draft_id,ref_id,record_id,payload,local_hash,state,updated_at,create_token)
                           VALUES('v','r','recTest','{}',?,'已通过','now','fixture')""", (binding_hash,))
        self.ref.update(submission_source='同事',submitter_id='ou_author')
        config = {'app_id':'cli_stub','table_url':'https://tenant.feishu.cn/base/mocktoken?table=tblMock',
                  'submitter_id':'ou_author','feishu_claim_directory':r'\\server\share'}
        adapter = Mock()
        adapter.get_record.side_effect=lambda *_: copy.deepcopy(record)
        adapter.update_record.side_effect=lambda *args: record['fields'].update(args[-1])
        task={'ref_id':'r','variant_id':'v'}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            shared=root/'shared'
            shared.mkdir()
            with patch.object(pipeline,'Path',side_effect=lambda value: shared if value==config['feishu_claim_directory'] else Path(value)), \
                 patch.object(pipeline,'load_ref',return_value=self.ref), patch.object(studio,'config',return_value=config), \
                 patch('feishu_adapter.FeishuAdapter',return_value=adapter):
                with patch.object(pipeline,'DATA',root/'first'),patch.dict(os.environ,{'MIXCUT_WORKSTATION_NAME':'first'}):
                    verify=pipeline._feishu_claim(self.db,task,'fixture',True)
                self.assertEqual(record['fields'].pop('出片电脑'),'first')
                with patch.object(pipeline,'DATA',root/'second'),patch.dict(os.environ,{'MIXCUT_WORKSTATION_NAME':'second'}):
                    with self.assertRaisesRegex(ValueError,'其他电脑'):
                        pipeline._feishu_claim(self.db,task,'fixture',True)
                record['fields'].update(审核状态='放弃',出片电脑='first')
                with self.assertRaisesRegex(ValueError,'审批状态'):
                    verify()
                self.assertEqual(adapter.update_record.call_count,1)

if __name__=='__main__':unittest.main()
