from click.testing import CliRunner
from cli_anything.mixcut.mixcut_cli import cli

def test_help_has_automatic_inbox_and_normal_handoff():
    runner = CliRunner()
    top = runner.invoke(cli, ['--json', '--help'])
    batch = runner.invoke(cli, ['content', 'batch', '--help'])
    assert top.exit_code == 0 and 'inbox' in top.output and 'content' in top.output
    assert batch.exit_code == 0 and 'handoff' in batch.output

def test_missing_database_fails_without_mutation(tmp_path):
    r=CliRunner().invoke(cli,['--database',str(tmp_path/'missing.db'),'tasks','list']); assert r.exit_code!=0 and not (tmp_path/'missing.db').exists()

def test_batch_handoff_requires_complete_input():
    result = CliRunner().invoke(cli, ['content', 'batch', 'handoff'])
    assert result.exit_code == 2 and 'Missing argument' in result.output
