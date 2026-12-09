import subprocess
import unittest
from unittest.mock import patch
from click.testing import CliRunner
from cli_anything.mixcut import mixcut_cli

class ContentCommandTests(unittest.TestCase):
    def test_batch_create_sends_distinct_references(self):
        with patch.object(mixcut_cli, 'run_studio') as call:
            result=CliRunner().invoke(mixcut_cli.cli, ['content','batch','create','--name','test','--item','r1=v1','--item','r2=v2'])
        self.assertEqual(result.exit_code,0,result.output)
        self.assertEqual(call.call_args.args[0], {'action':'v2-batch-create','name':'test','items':[{'ref_id':'r1','variant_id':'v1'},{'ref_id':'r2','variant_id':'v2'}]})
    def test_export_preserves_selection(self):
        with patch.object(mixcut_cli, 'run_studio') as call:
            result=CliRunner().invoke(mixcut_cli.cli, ['content','export-scripts','--ref','r1','--ref','r2'])
        self.assertEqual(result.exit_code,0,result.output)
        self.assertEqual(call.call_args.args[0], {'action':'v2-export-scripts','ref_ids':['r1','r2']})
    def test_pipeline_commands_use_studio_contract(self):
        for args, expected in [
            (['status'], {'action':'v2-pipeline-status'}),
            (['toggle','on'], {'action':'v2-pipeline-toggle','enabled':True}),
            (['toggle','off'], {'action':'v2-pipeline-toggle','enabled':False}),
            (['step'], {'action':'v2-pipeline-step'}),
            (['enqueue','--ref','r','--variant','v','--approval','a'], {'action':'v2-pipeline-enqueue','ref_id':'r','variant_id':'v','approval_id':'a'}),
            (['action','task-a','retry'], {'action':'v2-pipeline-action','task_id':'task-a','operation':'retry'}),
        ]:
            with patch.object(mixcut_cli,'run_studio') as call:
                result=CliRunner().invoke(mixcut_cli.cli,['content','pipeline',*args])
            self.assertEqual(result.exit_code,0,result.output)
            self.assertEqual(call.call_args.args[0],expected)

    def test_installed_command_exposes_content(self):
        result=subprocess.run([r'F:/codex/CLI-Anything/.venv/Scripts/cli-anything-mixcut.exe','content','--help'],capture_output=True,text=True,encoding='utf8')
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('export-scripts',result.stdout)
        self.assertIn('batch',result.stdout)

if __name__ == '__main__': unittest.main()
