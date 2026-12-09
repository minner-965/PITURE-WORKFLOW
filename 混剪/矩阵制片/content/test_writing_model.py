import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import writing_model as w
class Tests(unittest.TestCase):
 def test_command_and_output(self):
  def run(cmd,**kw):
   self.assertIn('--ephemeral',cmd);self.assertEqual(cmd[cmd.index('--sandbox')+1],'read-only');self.assertEqual(cmd[-1],'-');self.assertTrue(kw['input'].endswith('\n\nprompt'));self.assertNotIn('prompt',cmd)
   self.assertEqual(list(Path(cmd[cmd.index('--cd')+1]).iterdir()),[])
   Path(cmd[cmd.index('--output-last-message')+1]).write_text('{"ok":true}',encoding='utf8')
   return type('R',(),{'stdout':'{"model":"observed"}','stderr':'','returncode':0})()
  with patch.object(w.subprocess,'run',side_effect=run):
   x=w.CodexWriter(executable='codex',model='test-model');self.assertEqual(x.ask('prompt',{'required':['ok']}),{'ok':True});self.assertEqual(x.metadata['model'],'observed')
 def test_wait_and_no_fallback(self):
  self.assertIsInstance(w.classify_error('HTTP 429 quota'),w.WritingWaitError)
  self.assertIsInstance(w.classify_error('login required'),w.WritingWaitError)
  with self.assertRaises(w.WritingModelError):w.open_writer({'writing_provider':'other'})
  obj=type('Provider',(),{'ask':lambda self,p,s:{}})()
  self.assertIs(w.open_writer({'writing_provider':'configured'},configured_factory=lambda p:obj),obj)
 def test_configured_bridge_uses_stdin_and_reports_model(self):
  with tempfile.TemporaryDirectory() as td:
   exe=Path(td)/'bridge.exe';exe.touch()
   def run(cmd,**kw):
    self.assertEqual(cmd,[str(exe),'--writing-ai'])
    self.assertIn('secret-free prompt',kw['input'])
    return type('R',(),{'stdout':json.dumps({'answer':'{"ok":true}','provider':'provider','model':'model-x'}),'stderr':'','returncode':0})()
   with patch.object(w.subprocess,'run',side_effect=run):
    x=w.ConfiguredWriter(executable=str(exe));self.assertTrue(x.ask('secret-free prompt',{'required':['ok']})['ok'])
    self.assertEqual(x.metadata['model'],'model-x');self.assertEqual(x.metadata['calls'],1)

 def test_proxy_respects_explicit(self):
  with patch.object(w,'getproxies',return_value={'http':'http://system','https':'http://system'}):
   env=w.system_proxy_environment({'HTTP_PROXY':'http://custom'})
   self.assertEqual(env['HTTP_PROXY'],'http://custom');self.assertEqual(env['https_proxy'],'http://system')
   self.assertNotIn('https_proxy',w.system_proxy_environment({'ALL_PROXY':'http://custom'}))

 def test_bad_result(self):
  def run(cmd,**kw):
   Path(cmd[cmd.index('--output-last-message')+1]).write_text('{}',encoding='utf8')
   return type('R',(),{'stdout':'','stderr':'','returncode':0})()
  with patch.object(w.subprocess,'run',side_effect=run):
   with self.assertRaises(w.WritingModelError):w.CodexWriter(executable='codex',model='test-model').ask('x',{'required':['x']})
if __name__=='__main__':unittest.main()

