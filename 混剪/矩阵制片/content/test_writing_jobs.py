import sqlite3,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import writing_jobs as jobs
from writing_model import WritingWaitError
class Tests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.db=sqlite3.connect(Path(self.tmp.name)/'a.sqlite');self.db.executescript("CREATE TABLE refs(id TEXT PRIMARY KEY,rev INTEGER,data TEXT);INSERT INTO refs VALUES('a',1,'{}');CREATE TABLE settings(id INTEGER PRIMARY KEY,rev INTEGER,data TEXT);INSERT INTO settings VALUES(1,3,'{}');");self.req={'action':'v2-rewrite','ref_id':'a','variant_id':'v','version':7}
 def tearDown(self):self.db.close();self.tmp.cleanup()
 def defer(self):
  with patch.object(jobs.time,'time',return_value=1000):return jobs.defer(self.db,self.req,WritingWaitError('等待'))
 def test_exact_once(self):
  self.defer();seen=[]
  with patch.object(jobs.time,'time',return_value=1061):
   self.assertEqual('finished',jobs.resume(self.db,lambda p:seen.append(p) or {})['status']);self.assertEqual('idle',jobs.resume(self.db,lambda p:self.fail())['status'])
  self.assertEqual([self.req],seen)
 def test_wait(self):
  self.defer()
  def run(_):raise WritingWaitError('等候')
  with patch.object(jobs.time,'time',return_value=1061):self.assertEqual('waiting',jobs.resume(self.db,run)['status'])
  self.assertEqual(1181,jobs.list_jobs(self.db)[0]['next_at'])
 def test_stale(self):
  self.defer();self.db.execute('UPDATE refs SET rev=2');self.db.commit()
  with patch.object(jobs.time,'time',return_value=1061):self.assertEqual('failed',jobs.resume(self.db,lambda p:self.fail())['status'])
 def test_lease(self):
  self.defer();self.db.execute("UPDATE writing_jobs SET status='running',lease_until=2000");self.db.commit()
  with patch.object(jobs.time,'time',return_value=1100):self.assertEqual('waiting',jobs.resume(self.db,lambda p:self.fail())['status'])
  self.db.execute('UPDATE refs SET rev=2');self.db.commit()
  with patch.object(jobs.time,'time',return_value=2001):self.assertEqual('failed',jobs.resume(self.db,lambda p:self.fail())['status'])
 def test_two_connections_only_one_claims(self):
  import threading
  self.defer();entered=threading.Event();release=threading.Event();observed=[]
  path=self.db.execute('PRAGMA database_list').fetchone()[2]
  def execute():
   db=sqlite3.connect(path)
   try:
    def work(req):entered.set();release.wait(5);return {}
    observed.append(jobs.resume(db,work)['status'])
   finally:db.close()
  with patch.object(jobs.time,'time',return_value=1061):
   thread=threading.Thread(target=execute);thread.start()
   self.assertTrue(entered.wait(5))
   self.assertEqual('waiting',jobs.resume(self.db,lambda p:self.fail('second worker executed'))['status'])
   release.set();thread.join(5)
  self.assertEqual(['finished'],observed)
 def test_dedupe_and_failure(self):
  self.assertEqual(self.defer()['job_id'],self.defer()['job_id'])
  def run(_):raise ValueError('坏数据')
  with patch.object(jobs.time,'time',return_value=1061):self.assertEqual('failed',jobs.resume(self.db,run)['status'])
  with patch.object(jobs.time,'time',return_value=9999):self.assertEqual('idle',jobs.resume(self.db,run)['status'])
if __name__=='__main__':unittest.main()
