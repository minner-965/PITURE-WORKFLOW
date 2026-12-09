import json, hashlib
import pytest
from cli_anything.wechat_public.core import archive
URL='https://mp.weixin.qq.com/s?__biz=MzkwNTY1NzQ3MA%3D%3D&mid=123&idx=1&sn=abc'
HTML='<html><span id="activity-name">测试标题</span><span id="js_name">小马看跨境电商</span><script>var ct = "1769947200";</script><div id="js_content">'+('这是原文内容用于验证。'*12)+'</div></html>'
@pytest.fixture
def batch(tmp_path):
    cfg={'accounts':{c:{'collect_from':'2026-01-01' if c in ('xiaoma','kankan') else '2025-01-01','collect_through':'2026-11-30'} for c in archive.ACCOUNTS}}
    (tmp_path/'collection-scope.json').write_text(json.dumps(cfg),encoding='utf8');return tmp_path

def test_dry_run_does_not_write(batch):
    result=archive.import_trusted_html(batch,'xiaoma',URL,'测试标题',HTML);assert result['status']=='validated_dry_run';assert not (batch/'reader').exists()
def test_import_read_and_idempotence(batch):
    result=archive.import_trusted_html(batch,'xiaoma',URL,'测试标题',HTML,True);assert result['written'];got=archive.show(batch,'xiaoma','123-1');assert got['network_used'] is False;assert got['body_sha256']==result['body_sha256'];assert archive.import_trusted_html(batch,'xiaoma',URL,'测试标题',HTML,True)['status']=='already_present'
def test_reject_wrong_author(batch):
    with pytest.raises(archive.ArchiveError,match='author'):archive.import_trusted_html(batch,'xiaoma',URL,'测试标题',HTML.replace('小马看跨境电商','另一个号'),True)
    assert not (batch/'sources').exists()
def test_reject_wrong_title(batch):
    with pytest.raises(archive.ArchiveError,match='title'):archive.import_trusted_html(batch,'xiaoma',URL,'错误标题',HTML,True)
def test_reject_wrong_biz(batch):
    with pytest.raises(archive.ArchiveError,match='identifier'):archive.import_trusted_html(batch,'xiaoma',URL.replace('MzkwNTY1NzQ3MA%3D%3D','ZmFrZQ%3D%3D'),'测试标题',HTML,True)
def test_reject_outside_scope(batch):
    html=HTML.replace('1769947200','1735732800')
    with pytest.raises(archive.ArchiveError,match='scope'):archive.import_trusted_html(batch,'xiaoma',URL,'测试标题',html,True)
def test_reject_no_exact_instant(batch):
    with pytest.raises(archive.ArchiveError,match='instant'):archive.import_trusted_html(batch,'xiaoma',URL,'测试标题',HTML.replace('var ct = "1769947200";',''),True)
def test_reject_traversal(batch):
    archive.import_trusted_html(batch,'xiaoma',URL,'测试标题',HTML,True);p=batch/'reader/xiaoma/items/123-1.json';d=json.loads(p.read_text(encoding='utf8'));d['body_path']='../../other.txt';p.write_text(json.dumps(d),encoding='utf8')
    with pytest.raises(archive.ArchiveError,match='outside'):archive.show(batch,'xiaoma','123-1')
def test_snapshot_mismatch(batch):
    archive.import_trusted_html(batch,'xiaoma',URL,'测试标题',HTML,True);(batch/'preserved-2025-bodies.json').write_text(json.dumps({'articles':[{'account_key':'xiaoma','url':URL,'body_sha256':'wrong'}]}),encoding='utf8')
    with pytest.raises(archive.ArchiveError,match='SHA'):archive.show(batch,'xiaoma','123-1')
def test_conflict_does_not_overwrite(batch):
    archive.import_trusted_html(batch,'xiaoma',URL,'测试标题',HTML,True);p=batch/'sources/xiaoma/texts/123-1.txt';before=p.read_bytes()
    with pytest.raises(archive.ArchiveError,match='conflicts'):archive.import_trusted_html(batch,'xiaoma',URL,'测试标题',HTML.replace('这是原文内容','这是另一篇内容'),True)
    assert p.read_bytes()==before

def test_reject_canonical_identity_conflict(batch):
    html=HTML.replace('<html>','<html><link rel="canonical" href="https://mp.weixin.qq.com/s?__biz=MzkwNTY1NzQ3MA%3D%3D&amp;mid=999&amp;idx=1&amp;sn=abc">')
    with pytest.raises(archive.ArchiveError,match='canonical'):archive.import_trusted_html(batch,'xiaoma',URL,'测试标题',html,True)

def test_official_time_to_beijing_and_new_york_boundary(batch):
    from datetime import datetime,timezone
    stamp=int(datetime(2025,12,31,18,tzinfo=timezone.utc).timestamp())
    html=HTML.replace('1769947200',str(stamp));r=archive.import_trusted_html(batch,'xiaoma',URL,'测试标题',html,True)
    item=json.loads((batch/'reader/xiaoma/items/123-1.json').read_text(encoding='utf8'))
    assert item['published_at'].startswith('2026-01-01T02:00')
    assert item['published_at_original'].startswith('2025-12-31T13:00')
    assert '非客户端读屏' in item['published_at_origin']

def test_import_cross_day_sync_deduplicates(batch):
    from datetime import datetime,timezone
    import shutil,subprocess,sys
    stamp=int(datetime(2025,12,31,18,tzinfo=timezone.utc).timestamp())
    html=HTML.replace('1769947200',str(stamp)); archive.import_trusted_html(batch,'xiaoma',URL,'测试标题',html,True)
    reader=batch/'reader/xiaoma'; (reader/'list.json').write_text(json.dumps({'account':'小马看跨境电商','as_of':'2026-11-30','items':[{'title':'测试标题','date_label':'2025年12月31日','order':1}]} ,ensure_ascii=False),encoding='utf8')
    source=archive.DEFAULT_BATCH/'sync_reader.py';shutil.copy2(source,batch/'sync_reader.py')
    subprocess.run([sys.executable,str(batch/'sync_reader.py'),'xiaoma'],capture_output=True,check=True)
    rows=json.loads((batch/'sources/xiaoma/articles.json').read_text(encoding='utf8'))
    matches=[x for x in rows if x.get('title')=='测试标题'];assert len(matches)==1 and matches[0]['body_path']=='texts/123-1.txt';assert matches[0]['published_at'].startswith('2026-01-01T02:00')

def test_short_link_resolves_official_canonical_and_strips_tracking(batch):
    short='https://mp.weixin.qq.com/s/abcdShort';canonical=URL+'&scene=7&utm_source=tracking'
    html=HTML.replace('<html>',f'<html><meta property="og:url" content="{canonical.replace("&","&amp;")}">')
    result=archive.import_trusted_html(batch,'xiaoma',short,'测试标题',html,True)
    saved=json.loads((batch/'reader/xiaoma/items/123-1.json').read_text(encoding='utf8'))
    assert result['status']=='imported' and saved['url']==URL and archive.show(batch,'xiaoma','123-1')['body_sha256']==result['body_sha256']
    assert archive.import_trusted_html(batch,'xiaoma',short,'测试标题',html,True)['status']=='already_present'

def test_long_link_and_canonical_conflict_rejected(batch):
    html=HTML.replace('<html>',f'<html><meta property="og:url" content="{URL.replace("mid=123","mid=999").replace("&","&amp;")}">')
    with pytest.raises(archive.ArchiveError,match='canonical'):archive.import_trusted_html(batch,'xiaoma',URL,'测试标题',html,True)
    assert not (batch/'sources').exists()

def test_incomplete_short_link_identity_rejected(batch):
    with pytest.raises(archive.ArchiveError,match='canonical'):archive.import_trusted_html(batch,'xiaoma','https://mp.weixin.qq.com/s/short','测试标题',HTML,True)

def test_interruption_between_body_and_item_can_resume(batch,monkeypatch):
    original=archive._publish_new
    def interrupted(path,content):
        if path.suffix=='.json':raise OSError('simulated interruption')
        return original(path,content)
    monkeypatch.setattr(archive,'_publish_new',interrupted)
    with pytest.raises(OSError,match='interruption'):archive.import_trusted_html(batch,'xiaoma',URL,'测试标题',HTML,True)
    body=batch/'sources/xiaoma/texts/123-1.txt';assert body.exists() and not (batch/'reader/xiaoma/items/123-1.json').exists();expected=body.read_bytes()
    monkeypatch.setattr(archive,'_publish_new',original);res=archive.import_trusted_html(batch,'xiaoma',URL,'测试标题',HTML,True)
    assert res['status']=='imported' and body.read_bytes()==expected and archive.show(batch,'xiaoma','123-1')['integrity']=='computed_no_prior_digest'

def test_orphan_mismatch_is_never_overwritten(batch):
    path=batch/'sources/xiaoma/texts/123-1.txt';path.parent.mkdir(parents=True);path.write_text('existing',encoding='utf8')
    with pytest.raises(archive.ArchiveError,match='different content'):archive.import_trusted_html(batch,'xiaoma',URL,'测试标题',HTML,True)
    assert path.read_text(encoding='utf8')=='existing'

def test_concurrent_identical_imports_are_idempotent(batch):
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=6) as pool:
        results=list(pool.map(lambda _:archive.import_trusted_html(batch,'xiaoma',URL,'测试标题',HTML,True),range(6)))
    assert sum(x['status']=='imported' for x in results)==1
    assert sum(x['status']=='already_present' for x in results)==5
    assert archive.show(batch,'xiaoma','123-1')['body_sha256']==results[0]['body_sha256']

def test_partial_canonical_conflict_cannot_be_masked_by_full_input(batch):
    partial='https://mp.weixin.qq.com/s?__biz=MzkwNTY1NzQ3MA%3D%3D&amp;mid=999&amp;idx=1'
    html=HTML.replace('<html>',f'<html><link rel="canonical" href="{partial}">')
    with pytest.raises(archive.ArchiveError,match='canonical'):archive.import_trusted_html(batch,'xiaoma',URL,'测试标题',html,True)
    assert not (batch/'sources').exists()
