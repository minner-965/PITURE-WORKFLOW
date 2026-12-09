import json,sys,tempfile,unittest,types
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools/wechat-public/agent-harness'))
stub=types.ModuleType('cli_anything.wechat_public.production_cli')
stub.slots=stub.read_target=stub.write_target=lambda *a,**k:None
sys.modules['cli_anything.wechat_public.production_cli']=stub
from cli_anything.wechat_public import production_scaler as s

class ActivityTest(unittest.TestCase):
 def test_corruption_high_volume_and_waiting(self):
  slots=[{'slot':1,'pid':101,'active':True,'started':'2026-01-01T00:00:00+00:00'},{'slot':2,'pid':202,'active':True,'started':'2026-01-01T00:00:00+00:00'}]
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'worker.jsonl'
   lines=[json.dumps({'at':'2026-01-02T00:00:00+00:00','event':'phase','phase':'voice_wait_or_record','pid':101,'id':'real-recording'}),'broken {']
   lines += [json.dumps({'at':'2026-01-02T00:00:00+00:00','event':'idle','pid':999})]*2501
   lines += [json.dumps({'at':'2026-01-02T00:00:00+00:00','event':'semantic_deferred','pid':202,'id':'deferred'})]
   p.write_text('\n'.join(lines)+'\n',encoding='utf8');before=p.read_bytes();events=s.latest_slot_events(p,slots);self.assertEqual(p.read_bytes(),before)
   with patch.object(s,'process_counters',return_value=({101:0,202:0},{101:13.0,202:4.0})):
    cpu,working,activity,sustained=s.slot_activity(slots,events,{101:10.0,202:1.0},{101,202})
   self.assertEqual(activity[0]['phase'],'voice_wait_or_record');self.assertTrue(activity[0]['working']);self.assertEqual(activity[0]['article_id'],'real-recording')
   self.assertEqual(activity[1]['phase'],'semantic_deferred');self.assertFalse(activity[1]['working']);self.assertEqual(sustained,1)
 def test_new_pid_does_not_count_lifetime_cpu(self):
  slots=[{'slot':1,'pid':101,'active':True}];events=[{'pid':101,'phase':'voice_wait_or_record'}]
  with patch.object(s,'process_counters',return_value=({101:0,102:101},{101:900.0,102:100.0})):
   _,working,activity,_=s.slot_activity(slots,events,{},set())
  self.assertEqual(activity[0]['cpu_seconds_delta'],0);self.assertFalse(working)
 def test_old_pid_reuse_and_empty_poll(self):
  slots=[{'slot':1,'pid':101,'active':True,'started':'2026-01-03T00:00:00+00:00'}]
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'w.jsonl';p.write_text(json.dumps({'at':'2026-01-02T00:00:00+00:00','pid':101,'phase':'voice_wait_or_record'})+'\n'+json.dumps({'at':'2026-01-03T00:01:00+00:00','pid':101,'event':'idle'})+'\n',encoding='utf8')
   events=s.latest_slot_events(p,slots)
   with patch.object(s,'process_counters',return_value=({101:0},{101:12.0})):
    _,working,activity,_=s.slot_activity(slots,events,{101:10.0},{101})
   self.assertEqual(activity[0]['phase'],'idle');self.assertFalse(working)
if __name__=='__main__':unittest.main()
