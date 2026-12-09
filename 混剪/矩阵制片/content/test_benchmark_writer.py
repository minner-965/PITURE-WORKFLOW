import unittest
from unittest.mock import Mock,patch
import model
from writing_model import WritingWaitError
class TestBenchmarkProvider(unittest.TestCase):
 def test_text_uses_selected_writer_and_validates(self):
  writer=Mock();writer.ask.side_effect=[{'value':'bad'},{'value':'ok'}]
  visual=Mock();visual.bridge=False
  m=model.BenchmarkWriter({'writing_provider':'codex'},visual)
  # Replace the real provider after construction; no model process is started.
  m.writer=writer
  def check(v):
   if v['value']!='ok':raise ValueError('bad value')
  self.assertEqual(m.ask('prompt',{},check),{'value':'ok'})
  self.assertEqual(writer.ask.call_count,2);visual.ask.assert_not_called()
 def test_codex_schema_constraints_remain_in_output_validator(self):
  visual=Mock();visual.bridge=False
  with patch('writing_model.open_writer') as factory:
   factory.return_value.ask.return_value={'items':['x']}
   m=model.BenchmarkWriter({},visual)
   schema={'type':'object','properties':{'items':{'type':'array','uniqueItems':True,'minItems':1}}}
   check=Mock();m.ask('x',schema,check)
   passed=factory.return_value.ask.call_args.args[1]
   self.assertNotIn('uniqueItems',passed['properties']['items']);self.assertTrue(schema['properties']['items']['uniqueItems']);check.assert_called_once()

 def test_image_stays_on_visual_provider(self):
  visual=Mock();visual.bridge=True;visual.ask.return_value={'ok':True}
  with patch('writing_model.open_writer') as factory:
   m=model.BenchmarkWriter({},visual)
   self.assertEqual(m.ask('x',{},frames=[{'id':'x'}]),{'ok':True});factory.return_value.ask.assert_not_called()
 def test_wait_propagates_without_local_fallback(self):
  visual=Mock();visual.bridge=False
  with patch('writing_model.open_writer') as factory:
   factory.return_value.ask.side_effect=WritingWaitError('wait')
   with self.assertRaises(WritingWaitError):model.BenchmarkWriter({},visual).ask('x',{})
   visual.ask.assert_not_called()
if __name__=='__main__':unittest.main()
