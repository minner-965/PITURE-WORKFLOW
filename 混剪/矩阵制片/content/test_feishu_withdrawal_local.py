import unittest
import sqlite3
from contextlib import closing
from unittest.mock import patch

import feishu_studio as feishu
import script_pipeline as pipeline
import store
from test_feishu_studio import IntegrationTests


class WithdrawalTests(IntegrationTests):
    def test_callback_archives_once_and_invalidates_atomically(self):
        self.enqueue()
        self.remote(审核状态='通过')
        self.sync()
        cb = feishu.callbacks(self.db)
        expected = cb['local']('稿号')
        outcome = cb['withdraw']('稿号','依据不足','ou_reviewer','2026-12-05T00:00:00Z',expected,operation_id='op-1')
        self.assertTrue(outcome['withdrawn'])
        ref = store.load_ref(self.db,'素材号')
        self.assertFalse(ref['v2']['variants'])
        archive, = ref['withdrawn_creative']
        self.assertEqual((archive['draft_id'],archive['reviewer'],archive['reviewed_at'],archive['reason']),
                         ('稿号','ou_reviewer','2026-12-05T00:00:00Z','依据不足'))
        self.assertEqual(self.db.execute('SELECT status FROM script_pipeline_tasks').fetchone()[0], '已放弃')
        self.assertTrue(cb['local']('稿号')['withdrawn'])
        self.assertEqual(cb['local']('稿号')['operation_id'],'op-1')
        self.assertEqual(cb['withdraw']('稿号','依据不足','ou_reviewer','2026-12-05T00:00:00Z',expected,operation_id='op-1'),outcome)
        self.assertEqual(len(store.load_ref(self.db,'素材号')['withdrawn_creative']),1)

    def test_failure_rolls_back_archive_and_invalidation(self):
        self.enqueue()
        cb = feishu.callbacks(self.db)
        expected = cb['local']('稿号')
        with patch.object(pipeline,'abandon',side_effect=RuntimeError('fixture failure')):
            with self.assertRaises(RuntimeError):
                cb['withdraw']('稿号','原因','ou_test','time',expected,operation_id='op-2')
        ref = store.load_ref(self.db,'素材号')
        self.assertEqual(len(ref['v2']['variants']),1)
        self.assertFalse(ref.get('withdrawn_creative'))

    def test_published_and_pending_submission_are_retained(self):
        self.enqueue()
        cb = feishu.callbacks(self.db)
        expected = cb['local']('稿号')
        with patch.object(feishu,'production_status',return_value={'published':False,'frozen':True}):
            result = cb['withdraw']('稿号','原因','ou_test','time',expected,operation_id='op-3')
        self.assertEqual((result['published'],result['frozen']),(False,True))
        self.assertEqual(len(store.load_ref(self.db,'素材号')['v2']['variants']),1)
        with patch.object(feishu,'production_status',return_value={'published':True,'frozen':True}):
            result = cb['withdraw']('稿号','原因','ou_test','time',expected,operation_id='op-3')
        self.assertTrue(result['published'])
        self.assertTrue(result['withdrawn'])
        self.assertTrue(cb['local']('稿号')['published'])
        self.assertEqual(cb['withdraw']('稿号','原因','ou_test','time',expected,operation_id='op-3'),result)

    def test_real_published_receipt_survives_archiving(self):
        self.enqueue()
        self.remote(审核状态='通过')
        self.sync()
        approval = self.get()['approval']['id']
        with closing(sqlite3.connect(self.native)) as native, native:
            native.execute('CREATE TABLE PublishTasks(Platform TEXT,Status TEXT,PostUrl TEXT,Error TEXT,SourceApprovalId TEXT,BatchKey TEXT)')
            native.execute("INSERT INTO PublishTasks VALUES('douyin','published','https://example.test/receipt','',?,'')",(approval,))
        self.db.execute("UPDATE script_pipeline_tasks SET status='已送收件'")
        self.db.commit()
        cb = feishu.callbacks(self.db)
        expected = cb['local']('稿号')
        result = cb['withdraw']('稿号','撤稿','ou_test','time',expected,operation_id='op-published')
        self.assertTrue(result['published'])
        self.assertEqual(self.db.execute('SELECT status FROM script_pipeline_tasks').fetchone()[0],'已发布')
        self.assertEqual(cb['local']('稿号')['url'],'https://example.test/receipt')
        with closing(sqlite3.connect(self.native)) as native:
            self.assertEqual(native.execute('SELECT PostUrl FROM PublishTasks').fetchone()[0],'https://example.test/receipt')


if __name__ == '__main__':
    unittest.main()
