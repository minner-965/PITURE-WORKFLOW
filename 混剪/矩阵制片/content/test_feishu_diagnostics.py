import sqlite3,unittest
from unittest.mock import patch
import feishu_review as review
class DiagnosticTests(unittest.TestCase):
 def setUp(self):self.db=sqlite3.connect(':memory:');review.init(self.db);self.db.commit()
 def tearDown(self):self.db.close()
 def test_real_exception_is_redacted_in_event_and_notice(self):
  def fail(*args):raise ValueError('复核回调失败 secret=fake-secret-123 Authorization: Bearer test-token-456 cookie=session-789')
  with patch.object(review,'_sync_impl',side_effect=fail):
   with self.assertRaises(ValueError):review.sync(self.db,None,{}, {},sensitive=('fake-secret-123','test-token-456','session-789'))
  event=self.db.execute('select kind,message from feishu_review_events').fetchone();notice=self.db.execute('select kind,message from feishu_review_notice').fetchone()
  self.assertEqual('sync_other',event[0]);self.assertEqual(event[1],notice[1]);self.assertIn('ValueError',event[1]);self.assertIn('复核回调失败',event[1]);self.assertIn('test_feishu_diagnostics.py',event[1]);
  for secret in ('fake-secret-123','test-token-456','session-789'):self.assertNotIn(secret,event[1])
 def test_sensitive_key_patterns_are_redacted_without_explicit_values(self):
  text=review._safe_diagnostic(RuntimeError('app_secret=abcd1234 api_key:xy9876 tokenless'))
  self.assertNotIn('abcd1234',text);self.assertNotIn('xy9876',text);self.assertIn('RuntimeError',text)
 def test_notice_names_the_failed_sync_step(self):
  class OfflineTable:
   def list_records(self,token,table):
    raise ConnectionError('模拟断线')
  with self.assertRaises(ConnectionError):
   review.sync(self.db,OfflineTable(),{'enabled':True,'app_token':'mock-app-token','table_id':'mock-id'}, {})
  notice=self.db.execute('select message from feishu_review_notice').fetchone()[0]
  self.assertIn('读取飞书记录失败：ConnectionError: 模拟断线',notice)
 def test_long_message_is_bounded(self):
  self.assertLess(len(review._safe_diagnostic(ValueError('x'*5000))),750)
if __name__=='__main__':unittest.main()
