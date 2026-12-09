import tempfile, unittest
from pathlib import Path
from click.testing import CliRunner
from cli_anything.mixcut.mixcut_cli import cli
class Smoke(unittest.TestCase):
 def test_help(self):
  r=CliRunner().invoke(cli,['--json','--help']); self.assertEqual(r.exit_code,0);self.assertIn('inbox',r.output)
 def test_missing_db(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'missing.db';r=CliRunner().invoke(cli,['--database',str(p),'tasks','list']);self.assertNotEqual(r.exit_code,0);self.assertFalse(p.exists())
 def test_handoff_requires_arguments(self):
  self.assertNotEqual(CliRunner().invoke(cli,['batch','handoff']).exit_code,0)
if __name__ == '__main__': unittest.main()
