import argparse,json,msvcrt,subprocess,sys,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import batch,general_observation as g,local_worker as w

class DeferredWork(unittest.TestCase):
 def test_real_lock_contention_is_immediate_and_recovers(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d); lock=root/'production-feed/semantic-cache/model.lock';lock.parent.mkdir(parents=True);lock.write_bytes(b"0")
   code="import msvcrt,sys; f=open(sys.argv[1],\"r+b\"); msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1); print(\"locked\",flush=True); sys.stdin.readline(); f.seek(0); msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)"
   proc=subprocess.Popen([sys.executable,'-u','-c',code,str(lock)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
   try:
    self.assertEqual(proc.stdout.readline().strip(),'locked')
    with patch.object(batch,'ROOT',root):
     t=time.monotonic()
     with self.assertRaises(g.SemanticBusy):
      with g.semantic_lock(defer_if_busy=True):pass
     self.assertLess(time.monotonic()-t,1)
     proc.stdin.write('release\n');proc.stdin.flush();self.assertEqual(proc.wait(timeout=5),0)
     with g.semantic_lock(defer_if_busy=True):pass
   finally:
    if proc.poll() is None:proc.kill();proc.wait()
    proc.stdin.close();proc.stdout.close()
 def test_real_prepared_plan_runs_before_unprepared(self):
  rows,_=batch.snapshot();x=next(r for r in rows if r['id']=='four-9dfd60ca010b35941c84')
  x=dict(x);x['project']=str(ROOT/'staging/general-observation-validation'/x['id']);x['state']='待自动复核';x['other']=None
  self.assertTrue((Path(x['project'])/'plan.json').is_file())
  other=dict(x,id='uncached-synthetic',position_hint=x['position_hint']-1,project=str(ROOT/'staging/general-observation-validation/never-created'))
  source=json.loads((ROOT/'production-feed/sources.json').read_text(encoding='utf8'))['articles'];entry=next(r for r in source if r['article_id']==x['id']);item=w.selected_item(x,entry)
  feed={x['id']:entry,other['id']:entry};writes=[];events=[]
  args=argparse.Namespace(id=None,revision=False,repair=False,from_position=1,retry=False,dry_run=True)
  with patch.object(w,'free_memory_gib',return_value=16),patch.object(w,'feed_sync',return_value=feed),patch.object(batch,'snapshot',return_value=([other,x],[])),patch.object(w,'protected_deliveries',return_value=({},0)),patch.object(w,'selected_item',return_value=item),patch.object(batch,'batch_verified',return_value=False),patch.object(batch,'write',side_effect=lambda p,v:writes.append((p,v))),patch.object(w,'log',side_effect=lambda *a,**k:events.append((a,k))),patch.object(g,'semantic_lock',side_effect=AssertionError('must not call model')):
   self.assertEqual(w.run_cycle(args),'done')
  self.assertEqual(writes[-1][1]['status'],'preflight_ok');self.assertTrue(any(k.get('id')==x['id'] for _,k in events))
 def test_worker_deferral_is_retryable_not_failure(self):
  rows,_=batch.snapshot();x=next(r for r in rows if r['id']=='four-9dfd60ca010b35941c84')
  with tempfile.TemporaryDirectory() as d:
   x=dict(x,project=str(Path(d)/'project'),state='待自动复核',other=None)
   entries=json.loads((ROOT/'production-feed/sources.json').read_text(encoding='utf8'))['articles'];entry=next(r for r in entries if r['article_id']==x['id']);item=w.selected_item(x,entry);writes=[]
   args=argparse.Namespace(id=None,revision=False,repair=False,from_position=1,retry=False,dry_run=True)
   with patch.object(w,'free_memory_gib',return_value=16),patch.object(w,'feed_sync',return_value={x['id']:entry}),patch.object(batch,'snapshot',return_value=([x],[])),patch.object(w,'protected_deliveries',return_value=({},0)),patch.object(w,'selected_item',return_value=item),patch.object(batch,'batch_verified',return_value=False),patch.object(batch,'write',side_effect=lambda p,v:writes.append(v)),patch.object(w,'log'),patch.object(w.composer,'compose',side_effect=ValueError()),patch.object(w.composer,'compose_nail',side_effect=ValueError()),patch.object(g,'compose',side_effect=g.SemanticBusy('busy')):
    before=time.time();self.assertEqual(w.run_cycle(args),'deferred')
   self.assertEqual(writes[-1]['status'],'semantic_deferred');self.assertGreaterEqual(writes[-1]['retry_after'],before+29);self.assertNotIn('fingerprint',writes[-1])
if __name__=='__main__':unittest.main()
