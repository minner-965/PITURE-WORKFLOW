import json,hashlib
from pathlib import Path
from cli_anything.wechat_public import production_feed as feed

def put(p,obj):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(obj,ensure_ascii=False),encoding='utf8')

def fixture(tmp_path):
    cfg={'accounts':{c:{'collect_from':'2026-01-01' if c in ('xiaoma','kankan') else '2025-01-01','collect_through':'2026-11-30'} for c in ('xiaoma','kankan','analysis','baixiaomiao')}};put(tmp_path/'collection-scope.json',cfg)
    rows=[{'id':'four-x1','account_key':'xiaoma','account':'小马看跨境电商','title':'同一标题','published_at':'2026-10-02','date_precision':'date','in_range':True,'url':'','body_path':''},{'id':'four-x2','account_key':'xiaoma','account':'小马看跨境电商','title':'微信优先','published_at':'2026-10-03','date_precision':'date','in_range':True,'url':'https://mp.weixin.qq.com/s?__biz=MzkwNTY1NzQ3MA%3D%3D&mid=123&idx=1&sn=abc','body_path':str(tmp_path/'sources/xiaoma/texts/123-1.txt')},{'id':'four-old','account_key':'xiaoma','account':'小马看跨境电商','title':'旧未采','published_at':'2025-03-01','date_precision':'date','in_range':False}]
    p=tmp_path/'sources/xiaoma/texts/123-1.txt';p.parent.mkdir(parents=True);p.write_text('原生微信正文',encoding='utf8');put(tmp_path/'queue.json',{'articles':rows});return tmp_path

def edition(root,aid,title,name='one',url='https://www.amz123.com/t/one'):
    base=root/'sources/xiaoma/public-index/cli-editions';body=('作者署名版有效内容。'*20).encode();p=base/'texts'/f'{name}.txt';p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(body)
    put(base/f'{name}.json',{'account_key':'xiaoma','account':'小马看跨境电商','title':title,'catalog_id':aid,'source_url':url,'author_url':'https://www.amz123.com/author-96','site_date':'2026-10-04 01:00','body_sha256':hashlib.sha256(body).hexdigest(),'text_path':f'texts/{name}.txt','wechat_original':False})

def test_wechat_preferred_and_unique_author_alternative(tmp_path):
    r=fixture(tmp_path);edition(r,'four-x2','微信优先');result=feed.build(r,as_of='2026-11-30');a=result['articles'];assert len(a)==1 and a[0]['selected']['kind']=='wechat';assert a[0]['alternatives'][0]['kind']=='author_edition' and a[0]['alternatives'][0]['site_date']=='2026-10-04 01:00'

def test_signed_edition_no_fabricated_wechat_time(tmp_path):
    r=fixture(tmp_path);edition(r,'four-x1','同一标题');a=next(x for x in feed.build(r,as_of='2026-11-30')['articles'] if x['article_id']=='four-x1');assert a['selected']['kind']=='author_edition' and a['catalog_published_at']=='2026-10-02' and a['date_precision']=='date';assert a['selected']['site_date']=='2026-10-04 01:00'

def test_bad_hash_wrong_account_or_only_title_never_included(tmp_path):
    r=fixture(tmp_path);edition(r,'four-x1','同一标题');p=r/'sources/xiaoma/public-index/cli-editions/one.json';d=json.loads(p.read_text(encoding='utf8'));d['body_sha256']='bad';put(p,d);assert all(x['article_id']!='four-x1' for x in feed.build(r,as_of='2026-11-30')['articles'])

def test_legacy_same_title_links_only_unique_and_actual_body(tmp_path):
    r=fixture(tmp_path);base=r/'sources/xiaoma/public-index';p=base/'amz123-column/texts/1.txt';p.parent.mkdir(parents=True);p.write_text('独立作者正文。'*30,encoding='utf8');put(base/'amz123-column/archive.json',[{'account':'小马看跨境电商','title':'同一标题','source_url':'https://www.amz123.com/t/old','source_published_at':'2026-10-04','text_path':'amz123-column/texts/1.txt','wechat_source':False,'verification':'作者核对'}]);a=next(x for x in feed.build(r,as_of='2026-11-30')['articles'] if x['article_id']=='four-x1');assert a['selected']['kind']=='author_edition' and '未记录摘要' in a['selected']['integrity']

def test_scope_reproducible_and_future_asof(tmp_path):
    r=fixture(tmp_path);edition(r,'four-x1','同一标题');q=json.loads((r/'queue.json').read_text(encoding='utf8'));q['articles'][0].update(published_at='2026-12-02',date_precision='date',in_range=False);put(r/'queue.json',q)
    assert all(x['article_id']!='four-x1' for x in feed.build(r,'2026-12-02')['articles'])
    assert any(x['article_id']=='four-x1' for x in feed.build(r,'2026-12-03')['articles'])

def test_sync_incremental_no_duplicate(tmp_path):
    r=fixture(tmp_path);edition(r,'four-x1','同一标题');first=feed.sync(r,'2026-11-30');data=json.loads(Path(first['path']).read_text(encoding='utf8'));assert len({x['article_id'] for x in data['articles']})==len(data['articles']);second=feed.sync(r,'2026-11-30');assert first['counts']==second['counts']

def test_real_sync_and_queue_future_asof_boundaries(tmp_path):
    import os,shutil,subprocess,sys
    from cli_anything.wechat_public.core.archive import DEFAULT_BATCH
    root=tmp_path/'batch';root.mkdir();shutil.copy2(DEFAULT_BATCH/'sync_reader.py',root/'sync_reader.py');shutil.copy2(DEFAULT_BATCH/'queue.py',root/'queue.py');shutil.copy2(DEFAULT_BATCH/'scope_policy.py',root/'scope_policy.py')
    cfg={'accounts':{c:{'collect_from':'2026-01-01' if c in ('xiaoma','kankan') else '2025-01-01','collect_through':'2026-11-30'} for c in ('xiaoma','kankan','analysis','baixiaomiao')},'preserved_2025_snapshot':'preserved-2025-bodies.json'};put(root/'collection-scope.json',cfg);put(root/'preserved-2025-bodies.json',{'articles':[]})
    reader=root/'reader/xiaoma';put(reader/'list.json',{'account':'小马看跨境电商','as_of':'2026-12-03','items':[{'title':'跨北京日','date_label':'2026年12月2日','order':1}]})
    text=root/'sources/xiaoma/texts/123-1.txt';text.parent.mkdir(parents=True);text.write_text('正文内容',encoding='utf8');put(reader/'items/123-1.json',{'account':'小马看跨境电商','title':'跨北京日','url':'https://mp.weixin.qq.com/s?__biz=MzkwNTY1NzQ3MA%3D%3D&mid=123&idx=1&sn=abc','published_at':'2026-12-03T02:00:00+08:00','published_at_original':'2026-12-02T13:00:00-05:00','published_at_origin':'官方时间换算','body_path':'texts/123-1.txt'})
    for c in ('kankan','analysis','baixiaomiao'):put(root/'sources'/c/'articles.json',[])
    subprocess.run([sys.executable,str(root/'sync_reader.py'),'xiaoma'],check=True,capture_output=True,env=dict(os.environ,PYTHONUTF8='1'))
    for asof,expected in [('2026-12-02',False),('2026-12-03',True)]:
        subprocess.run([sys.executable,str(root/'queue.py'),'status','--as-of',asof],check=True,capture_output=True,env=dict(os.environ,PYTHONUTF8='1'))
        q=json.loads((root/'queue.json').read_text(encoding='utf8'));matches=[x for x in q['articles'] if x['title']=='跨北京日'];assert len(matches)==1 and matches[0]['in_range'] is expected

def test_feed_unchanged_does_not_rewrite_but_changed_body_is_detected(tmp_path):
    r=fixture(tmp_path);edition(r,'four-x1','同一标题');first=feed.sync(r,'2026-11-30');p=Path(first['path']);old=p.stat().st_mtime_ns
    second=feed.sync(r,'2026-11-30');assert second['status']=='unchanged' and p.stat().st_mtime_ns==old
    body=r/'sources/xiaoma/public-index/cli-editions/texts/one.txt';body.write_text('损坏内容'*30,encoding='utf8');third=feed.sync(r,'2026-11-30');assert third['status']=='updated';new=json.loads(p.read_text(encoding='utf8'));assert all(x['article_id']!='four-x1' for x in new['articles'])

def test_concurrent_feed_sync_publishes_one_consistent_snapshot(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    r=fixture(tmp_path);edition(r,'four-x1','同一标题')
    with ThreadPoolExecutor(max_workers=3) as pool:results=list(pool.map(lambda _:feed.sync(r,'2026-11-30'),range(3)))
    assert sorted(x['status'] for x in results)==['unchanged','unchanged','updated']
    p=Path(results[0]['path']);assert len(json.loads(p.read_text(encoding='utf8'))['articles'])==2

def test_index_refresh_atomic_unchanged_and_concurrent(tmp_path):
    import subprocess,sys,shutil,os
    from concurrent.futures import ThreadPoolExecutor
    from cli_anything.wechat_public.core.archive import DEFAULT_BATCH
    root=tmp_path/'work'/'batch';root.mkdir(parents=True)
    for f in ('refresh_article_index.py','generate_article_index.py'):shutil.copy2(DEFAULT_BATCH/f,root/f)
    put(root/'queue.json',{'articles':[{'id':'four-1','account_key':'xiaoma','account':'小马看跨境电商','title':'标题一','published_at':'2026-02-01','date_precision':'date','in_range':True}]})
    def run():
        p=subprocess.run([sys.executable,str(root/'refresh_article_index.py')],capture_output=True,text=True,encoding='utf8',env=dict(os.environ,PYTHONUTF8='1'));assert p.returncode==0,p.stderr;return json.loads(p.stdout)
    with ThreadPoolExecutor(max_workers=3) as pool:results=list(pool.map(lambda _:run(),range(3)))
    assert sorted(x['status'] for x in results)==['unchanged','unchanged','updated'];page=root/'文章目录.html';before=page.stat().st_mtime_ns;assert page.read_text(encoding='utf8').endswith('</html>')
    assert run()['status']=='unchanged' and page.stat().st_mtime_ns==before
    q=json.loads((root/'queue.json').read_text(encoding='utf8'));q['articles'][0]['title']='标题更新';put(root/'queue.json',q)
    assert run()['status']=='updated' and '标题更新' in page.read_text(encoding='utf8')
