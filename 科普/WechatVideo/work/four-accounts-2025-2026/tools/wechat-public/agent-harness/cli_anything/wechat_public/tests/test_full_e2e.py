import json,os,shutil,subprocess,sys
from pathlib import Path
import pytest

def _resolve_cli(name):
    path=shutil.which(name)
    if path:return [path]
    if os.environ.get('CLI_ANYTHING_FORCE_INSTALLED')=='1':raise RuntimeError(name+' not installed on PATH')
    return [sys.executable,'-m','cli_anything.wechat_public']
CLI=_resolve_cli('cli-anything-wechat-public')
def run(*args):return subprocess.run(CLI+list(args),capture_output=True,text=True,encoding='utf8')
def test_installed_help():assert run('--help').returncode==0

def test_installed_real_archive():
    p=run('--json','archive','show','--account','xiaoma','--source-id','2247508448-1');assert p.returncode==0,p.stderr
    d=json.loads(p.stdout);assert d['integrity']=='verified_against_snapshot' and d['network_used'] is False;assert Path(d['body_path']).is_file();print('Actual archive:',d['body_path'])
def test_status_local():
    p=run('--json','archive','status');assert p.returncode==0,p.stderr;d=json.loads(p.stdout);assert d['accounts']['xiaoma']['verified']>=1

def test_wrong_account_fails():
    p=run('--json','archive','show','--account','kankan','--source-id','2247508448-1');assert p.returncode!=0

def test_installed_import_html_isolated(tmp_path):
    from test_core import URL,HTML
    root=tmp_path/'batch';root.mkdir();config={'accounts':{'xiaoma':{'collect_from':'2026-01-01','collect_through':'2026-11-30'}}};(root/'collection-scope.json').write_text(json.dumps(config),encoding='utf8');html=root/'official-export.html';html.write_text(HTML,encoding='utf8')
    args=['--json','--batch',str(root),'archive','import-html','--account','xiaoma','--url',URL,'--title','测试标题','--html-file',str(html),'--trusted-export']
    preview=run(*args);assert preview.returncode==0,preview.stderr;assert json.loads(preview.stdout)['written'] is False
    done=run(*args,'--apply');assert done.returncode==0,done.stderr;d=json.loads(done.stdout);assert d['written'] and Path(d['body_path']).is_file()
    check=run('--json','--batch',str(root),'archive','show','--account','xiaoma','--source-id','123-1');assert check.returncode==0,check.stderr;assert json.loads(check.stdout)['body_sha256']==d['body_sha256'];print('Imported fixture:',d['body_path'])

def test_cli_reports_challenge_without_network(monkeypatch):
    from click.testing import CliRunner
    from cli_anything.wechat_public.wechat_public_cli import cli
    from cli_anything.wechat_public.core import public_web
    def challenge(*a,**k):raise public_web.PublicWebError('challenge','fixture verification page')
    monkeypatch.setattr(public_web,'fetch_article',challenge)
    result=CliRunner().invoke(cli,['--json','article','fetch','https://mp.weixin.qq.com/s/test'])
    assert result.exit_code!=0 and 'challenge' in result.output

def test_repl_exits_with_piped_input():
    p=subprocess.run(CLI,input='exit\n',capture_output=True,text=True,encoding='utf8');assert p.returncode==0,p.stderr

def test_fetch_one_call_archives_result(monkeypatch,tmp_path):
    from click.testing import CliRunner
    from cli_anything.wechat_public.wechat_public_cli import cli
    from cli_anything.wechat_public.core import public_web
    from test_core import URL,HTML
    root=tmp_path/'batch';root.mkdir();(root/'collection-scope.json').write_text(json.dumps({'accounts':{'xiaoma':{'collect_from':'2026-01-01','collect_through':'2026-11-30'}}}),encoding='utf8')
    calls=[]
    def fetch_once(url,timeout):calls.append(url);return public_web.parse_article(HTML,url)
    monkeypatch.setattr(public_web,'fetch_article',fetch_once)
    result=CliRunner().invoke(cli,['--json','--batch',str(root),'article','fetch',URL,'--account','xiaoma','--title','测试标题','--apply'])
    assert result.exit_code==0,result.output; data=json.loads(result.output);assert calls==[URL] and data['written'] is True and data['network_used'] is True
    item=json.loads(Path(data['item_path']).read_text(encoding='utf8'));assert item['official_published_at'] and '非客户端读屏' in item['published_at_origin'];assert item['source']=='微信官方公开网页实时获取'

def test_fetch_missing_parameters_fails_before_network(monkeypatch):
    from click.testing import CliRunner
    from cli_anything.wechat_public.wechat_public_cli import cli
    from cli_anything.wechat_public.core import public_web
    def forbidden(*args,**kwargs):raise AssertionError('network must not be called')
    monkeypatch.setattr(public_web,'fetch_article',forbidden)
    result=CliRunner().invoke(cli,['article','fetch','https://mp.weixin.qq.com/s/test','--apply'])
    assert result.exit_code!=0 and '--account' in result.output

def test_installed_short_link_import_and_retry(tmp_path):
    from test_core import URL,HTML
    root=tmp_path/'batch';root.mkdir();(root/'collection-scope.json').write_text(json.dumps({'accounts':{'xiaoma':{'collect_from':'2026-01-01','collect_through':'2026-11-30'}}}),encoding='utf8')
    html=root/'official.html';html.write_text(HTML.replace('<html>',f'<html><meta property="og:url" content="{URL.replace("&","&amp;")}&amp;scene=1">'),encoding='utf8')
    args=['--json','--batch',str(root),'archive','import-html','--account','xiaoma','--url','https://mp.weixin.qq.com/s/exampleShort','--title','测试标题','--html-file',str(html),'--trusted-export','--apply']
    first=run(*args);second=run(*args);assert first.returncode==second.returncode==0,(first.stderr,second.stderr)
    assert json.loads(first.stdout)['status']=='imported' and json.loads(second.stdout)['status']=='already_present'
    item=json.loads((root/'reader/xiaoma/items/123-1.json').read_text(encoding='utf8'));assert item['url']==URL
