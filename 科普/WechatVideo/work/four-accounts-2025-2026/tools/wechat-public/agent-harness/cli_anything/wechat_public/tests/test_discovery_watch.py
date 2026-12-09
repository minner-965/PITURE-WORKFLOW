import json
from pathlib import Path
from bs4 import BeautifulSoup
from cli_anything.wechat_public import discovery_watch as w,author_catalog_cli as cat
from test_production_feed import fixture,put

def html(author,rows,next_url=None):
    entries=''.join(f'<div class="article-item-container"><a class="article-title" href="/t/{i}">{t}</a><span>{day}</span></div>' for i,t,day in rows)
    nav=f'<a href="{next_url}">下一页</a>' if next_url else ''
    return BeautifulSoup(f'<div>{author}</div>'+entries+nav,'html.parser')

def test_both_author_catalogs_follow_own_visible_next():
    for key,n,name in [('xiaoma',96,'小马看跨境电商'),('kankan',38,'侃侃跨境那些事儿')]:
        page=f'https://www.amz123.com/author-{n}';s=html(name,[('a','标题','2026-11-01')],f'/author-{n}/2');rows,next_url=cat.parse_catalog(s,page)
        assert rows[0]['title']=='标题' and next_url==page+'/2'

def test_incremental_catalog_matches_and_preserves_unmatched(tmp_path,monkeypatch):
    root=fixture(tmp_path);calls=[]
    def fetch(url,timeout):
        calls.append(url);n=len(calls);return html('小马看跨境电商', [('new','同一标题','2026-10-04'),('other','尚无微信目录','2026-10-05')],'/author-96/2' if n==1 else None)
    monkeypatch.setattr(cat,'fetch_catalog',fetch);monkeypatch.setattr(w.time,'sleep',lambda _:None)
    result=w.discover(root,'xiaoma',max_pages=3);assert len(calls)==2 and result['matched']==1 and result['unmatched']==1
    pending=json.loads(Path(result['unmatched_file']).read_text(encoding='utf8'));assert pending['articles'][0]['wechat_original'] is False
    again=w.discover(root,'xiaoma');assert again['status']=='backoff' and len(calls)==2

def test_restriction_persists_and_next_account_stops(tmp_path,monkeypatch):
    root=fixture(tmp_path);calls=[]
    def restricted(url,timeout):calls.append(url);raise cat.SourceProblem('restricted','verification')
    monkeypatch.setattr(cat,'fetch_catalog',restricted)
    first=w.discover(root,'xiaoma');second=w.discover(root,'kankan');assert first['status']==second['status']=='restricted_site_stopped' and len(calls)==1

def test_network_timeout_backoff_without_site_block(tmp_path,monkeypatch):
    root=fixture(tmp_path);calls=[]
    def timeout(url,timeout):calls.append(url);raise cat.SourceProblem('network_error','timeout')
    monkeypatch.setattr(cat,'fetch_catalog',timeout);assert w.discover(root,'xiaoma')['status']=='backoff_after_error';assert w.discover(root,'xiaoma')['status']=='backoff';assert len(calls)==1 and not w.host_stop(root,'www.amz123.com').exists()

def test_trusted_official_export_inbox_only(tmp_path):
    from test_core import URL,HTML
    root=fixture(tmp_path);inbox=root/'official-html-inbox/xiaoma';inbox.mkdir(parents=True);(inbox/'a.html').write_text(HTML,encoding='utf8');put(inbox/'a.json',{'trusted_export':True,'title':'测试标题','url':URL.replace('mid=123','mid=124'),'html_path':'a.html'})
    first,changed=w.import_inbox(root);assert first[0]['status']=='imported' and changed==['xiaoma']
    second,changed=w.import_inbox(root);assert second==[] and changed==['xiaoma']
    progress=root/'tools/wechat-public/watch/inbox/xiaoma.json';state=json.loads(progress.read_text(encoding='utf8'));state['needs_sync']=False;put(progress,state)
    third,changed=w.import_inbox(root);assert third==[] and not changed

def test_untrusted_or_escaped_inbox_never_imported(tmp_path):
    root=fixture(tmp_path);inbox=root/'official-html-inbox/xiaoma';inbox.mkdir(parents=True);put(inbox/'a.json',{'trusted_export':False,'title':'x','url':'x','html_path':'../../secret.html'});out,changed=w.import_inbox(root);assert out[0]['status']=='invalid_or_unconfirmed' and not changed

def test_installed_watcher_help_without_network():
    from test_full_e2e import run
    p=run('feed','watch','--help');assert p.returncode==0 and '--continuous' in p.stdout and '--interval' in p.stdout

def test_dynamic_scope_defaults_and_explicit_asof(monkeypatch):
    from cli_anything.wechat_public.core import archive
    cfg={'collect_through':'2026-11-30'}
    assert archive.effective_through(cfg,'2026-12-05').isoformat()=='2026-12-05'
    monkeypatch.setenv('WECHAT_PUBLIC_AS_OF','2026-12-10');assert archive.effective_through(cfg).isoformat()=='2026-12-10'

def test_inbox_progress_reaches_21st_and_retries_changed_input(tmp_path,monkeypatch):
    root=fixture(tmp_path);inbox=root/'official-html-inbox/xiaoma';inbox.mkdir(parents=True);calls=[]
    for i in range(25):
        (inbox/f'{i:02}.html').write_text(f'body-{i}',encoding='utf8');put(inbox/f'{i:02}.json',{'trusted_export':True,'title':f'T{i}','url':f'https://mp.weixin.qq.com/s/test{i}','html_path':f'{i:02}.html'})
    def fake(batch,code,url,title,html,apply):calls.append((title,html));return {'status':'imported','written':True}
    monkeypatch.setattr(w.archive,'import_trusted_html',fake)
    first,_=w.import_inbox(root);second,_=w.import_inbox(root);third,_=w.import_inbox(root)
    assert len(first)==20 and len(second)==5 and third==[] and len(calls)==25
    (inbox/'00.html').write_text('new-body',encoding='utf8');fourth,_=w.import_inbox(root);assert len(fourth)==1 and calls[-1]==('T0',b'new-body')
    assert len(list(inbox.glob('*.json')))==25

def test_invalid_inbox_entries_do_not_starve_later_files(tmp_path,monkeypatch):
    root=fixture(tmp_path);inbox=root/'official-html-inbox/xiaoma';inbox.mkdir(parents=True)
    for i in range(22):put(inbox/f'{i:02}.json',{'trusted_export':False,'html_path':'missing.html'})
    first,_=w.import_inbox(root);second,_=w.import_inbox(root)
    assert len(first)==20 and len(second)==2 and all(x['status']=='invalid_or_unconfirmed' for x in first+second)

def test_continuous_transient_failure_backoff_then_resume(tmp_path,monkeypatch):
    root=fixture(tmp_path);calls=[];sleeps=[]
    def fake_cycle(*args):
        calls.append(1)
        if len(calls)==1:raise OSError('temporary replace failure')
        return {'ok':True}
    class StopLoop(Exception):pass
    def sleep(seconds):
        sleeps.append(seconds)
        if len(sleeps)==2:raise StopLoop()
    monkeypatch.setattr(w,'cycle',fake_cycle)
    import pytest
    with pytest.raises(StopLoop):w.watch_loop(root,True,1800,3,30,lambda _:None,sleep)
    state=json.loads((root/'tools/wechat-public/watch/service-status.json').read_text(encoding='utf8'))
    assert sleeps==[30,1800] and len(calls)==2 and state['status']=='running' and state['consecutive_errors']==0 and state['last_error']['message']=='temporary replace failure'

def test_once_error_returns_nonzero_and_persists(tmp_path,monkeypatch):
    from click.testing import CliRunner
    from cli_anything.wechat_public.wechat_public_cli import cli
    root=fixture(tmp_path)
    def fail(*args):raise TimeoutError('temporary timeout')
    monkeypatch.setattr(w,'cycle',fail)
    result=CliRunner().invoke(cli,['--batch',str(root),'feed','watch']);assert result.exit_code!=0
    state=json.loads((root/'tools/wechat-public/watch/service-status.json').read_text(encoding='utf8'));assert state['status']=='backoff' and state['consecutive_errors']==1
