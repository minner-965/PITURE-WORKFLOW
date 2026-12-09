import json
import pytest
from cli_anything.wechat_public import edition_batch_cli as mod

def put(path,data):path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(data,ensure_ascii=False),encoding='utf8')
@pytest.fixture
def project(tmp_path):
    cfg={'accounts':{'xiaoma':{'collect_from':'2026-01-01','collect_through':'2026-11-30'},'kankan':{'collect_from':'2026-01-01','collect_through':'2026-11-30'}}};put(tmp_path/'collection-scope.json',cfg)
    rows=[{'account_key':'xiaoma','in_range':True,'published_at':'2026-05-01','title':f'标题{i}'} for i in range(1,9)]
    rows+=[{'account_key':'xiaoma','in_range':True,'published_at':'2025-05-01','title':'旧年份'}, {'account_key':'xiaoma','in_range':None,'published_at':'2026-11-30','title':'待核标题'}]
    put(tmp_path/'queue.json',{'articles':rows});return tmp_path

def rows(*numbers):return [{'title':f'标题{i}','url':f'https://www.amz123.com/t/{i}','source_published_at':'2026-05-01'} for i in numbers]
def prep(project,items):
    f=project/'input.json';put(f,items);return f

def test_existing_legacy_old_stop_and_outside_do_not_fetch(project,monkeypatch):
    base=project/'sources/xiaoma/public-index';put(base/'amz123-column/archive.json',[{'source_url':'https://www.amz123.com/t/1'}]);put(base/'amz123-column/stop.json',{'url':'https://www.amz123.com/t/2','reason':'restriction/challenge'})
    stuff=rows(1,2,3);stuff[2]['source_published_at']='2025-01-01';stuff += [{'title':'旧年份','url':'https://www.amz123.com/t/old','site_date':'2026-02-01'},{'title':'待核标题','url':'https://www.amz123.com/t/pending','site_date':'2026-02-01'}]
    def forbidden(*a,**k):raise AssertionError('must not fetch')
    monkeypatch.setattr(mod.upstream,'capture_edition',forbidden)
    result=mod.collect_batch(project,'xiaoma',prep(project,stuff));status=[x['status'] for x in result['results'].values()];assert status.count('already_archived')==1 and status.count('previously_restricted')==1 and status.count('not_unique_2026_match')==2 and status.count('site_date_outside_or_unknown')==1

def test_receipt_skipped_and_title_passed_to_backend(project,monkeypatch):
    url='https://www.amz123.com/t/1';put(project/'sources/xiaoma/public-index/cli-editions/receipt.json',{'source_url':url});calls=[]
    def fake(batch,account,url,timeout,expected_title=None):calls.append((url,expected_title));return {'status':'saved_edition','source_url':url}
    monkeypatch.setattr(mod.upstream,'capture_edition',fake);monkeypatch.setattr(mod.time,'sleep',lambda n:None)
    result=mod.collect_batch(project,'xiaoma',prep(project,rows(1,2)));assert calls==[('https://www.amz123.com/t/2','标题2')];assert len(result['results'])==2

def test_interrupted_run_resume_does_not_repeat_success(project,monkeypatch):
    f=prep(project,rows(1,2));calls=[]
    def first(batch,account,url,timeout,expected_title=None):
        calls.append(url)
        if url.endswith('/2'):raise KeyboardInterrupt()
        return {'status':'saved_edition'}
    monkeypatch.setattr(mod.upstream,'capture_edition',first);monkeypatch.setattr(mod.time,'sleep',lambda n:None)
    with pytest.raises(KeyboardInterrupt):mod.collect_batch(project,'xiaoma',f)
    def second(batch,account,url,timeout,expected_title=None):calls.append(url);return {'status':'saved_edition'}
    monkeypatch.setattr(mod.upstream,'capture_edition',second);result=mod.collect_batch(project,'xiaoma',f)
    assert calls==['https://www.amz123.com/t/1','https://www.amz123.com/t/2'] and result['status']=='needs_review'
    assert result['results']['https://www.amz123.com/t/2']['attempts']==1

def test_new_restriction_stops_site_persistently(project,monkeypatch):
    f=prep(project,rows(1,2));calls=[]
    def fail(batch,account,url,timeout,expected_title=None):calls.append(url);raise mod.upstream.SourceProblem('restricted','verification')
    monkeypatch.setattr(mod.upstream,'capture_edition',fail);a=mod.collect_batch(project,'xiaoma',f);b=mod.collect_batch(project,'xiaoma',f)
    assert a['status']==b['status']=='stopped_restriction' and calls==['https://www.amz123.com/t/1']

def test_network_timeout_once_and_continue(project,monkeypatch):
    f=prep(project,rows(1,2));calls=[]
    def fake(batch,account,url,timeout,expected_title=None):
        calls.append(url)
        if url.endswith('/1'):raise mod.upstream.SourceProblem('network_error','timed out')
        return {'status':'saved_edition'}
    monkeypatch.setattr(mod.upstream,'capture_edition',fake);monkeypatch.setattr(mod.time,'sleep',lambda n:None)
    a=mod.collect_batch(project,'xiaoma',f);mod.collect_batch(project,'xiaoma',f)
    assert len(calls)==2 and next(iter(a['results'].values()))['status']=='network_error'

def test_duplicate_url_conflicting_title_never_fetched(project,monkeypatch):
    items=rows(1,2);items[1]['url']=items[0]['url']
    monkeypatch.setattr(mod.upstream,'capture_edition',lambda *a,**k:pytest.fail('ambiguous source fetched'))
    state=mod.collect_batch(project,'xiaoma',prep(project,items));assert list(state['results'].values())[0]['status']=='duplicate_title_conflict'

def test_jsonl_input_and_delay_minimum(project):
    f=project/'data.jsonl';f.write_text('\n'.join(json.dumps(x,ensure_ascii=False) for x in rows(1,2)),encoding='utf8');assert len(mod.load_input(f))==2
    with pytest.raises(ValueError,match='1.3'):mod.collect_batch(project,'xiaoma',f,delay=0.1)

def test_installed_collect_skips_legacy_without_network(tmp_path):
    import json
    from test_full_e2e import run
    put(tmp_path/'collection-scope.json',{'accounts':{'xiaoma':{'collect_from':'2026-01-01','collect_through':'2026-11-30'}}})
    put(tmp_path/'queue.json',{'articles':[{'account_key':'xiaoma','in_range':True,'published_at':'2026-03-01','title':'标题1'}]})
    url='https://www.amz123.com/t/1';put(tmp_path/'sources/xiaoma/public-index/amz123-column/archive.json',[{'source_url':url}]);inp=tmp_path/'items.json';put(inp,rows(1))
    p=run('--json','--batch',str(tmp_path),'sources','collect','--account','xiaoma','--input',str(inp));assert p.returncode==0,p.stderr
    records=[json.loads(x) for x in p.stdout.splitlines()];assert records[0]['status']=='already_archived' and records[-1]['status']=='complete';state=json.loads(__import__('pathlib').Path(records[-1]['progress']).read_text(encoding='utf8'));assert len(state['results'])==1

def test_throttle_at_least_1_3_seconds_between_requests(project,monkeypatch):
    f=prep(project,rows(1,2));clock=[100.0];waits=[]
    monkeypatch.setattr(mod.time,'monotonic',lambda:clock[0])
    def sleep(n):waits.append(n);clock[0]+=n
    monkeypatch.setattr(mod.time,'sleep',sleep)
    monkeypatch.setattr(mod.upstream,'capture_edition',lambda batch,account,url,timeout,expected_title=None:{'status':'saved_edition'})
    mod.collect_batch(project,'xiaoma',f);assert waits and waits[0]>=1.3-1e-9

def test_reconsider_new_catalog_match_without_retrying_timeout(project,monkeypatch):
    inp=prep(project,rows(1,2));qpath=project/'queue.json';q=json.loads(qpath.read_text(encoding='utf8'));q['articles']=[x for x in q['articles'] if x['title']!='标题2'];put(qpath,q)
    calls=[]
    def fake(batch,account,url,timeout,expected_title=None):
        calls.append(url)
        if url.endswith('/1'):raise mod.upstream.SourceProblem('network_error','timeout')
        return {'status':'saved_edition'}
    monkeypatch.setattr(mod.upstream,'capture_edition',fake);monkeypatch.setattr(mod.time,'sleep',lambda n:None)
    mod.collect_batch(project,'xiaoma',inp);q['articles'].append({'account_key':'xiaoma','in_range':True,'published_at':'2026-05-01','title':'标题2'});put(qpath,q)
    mod.collect_batch(project,'xiaoma',inp);assert calls==['https://www.amz123.com/t/1','https://www.amz123.com/t/2']

def test_retry_network_at_most_three_including_legacy_first(project,monkeypatch):
    f=prep(project,rows(1));calls=[]
    def fail(batch,account,url,timeout,expected_title=None):calls.append(timeout);raise mod.upstream.SourceProblem('network_error','timed out')
    monkeypatch.setattr(mod.upstream,'capture_edition',fail);mod.collect_batch(project,'xiaoma',f)
    for _ in range(5):r=mod.collect_batch(project,'xiaoma',f,timeout=45,retry_network=True)
    state=next(iter(r['results'].values()));assert calls==[20,45,45] and state['attempts']==3 and len(state['attempt_history'])==3

def test_legacy_error_counts_as_first_attempt(project,monkeypatch):
    f=prep(project,rows(1));url='https://www.amz123.com/t/1';out=project/'sources/xiaoma/public-index/cli-editions/progress';key=mod.sha256(str(f.resolve()).encode()).hexdigest()[:12]
    put(out/('xiaoma-'+key+'.json'),{'account':'xiaoma','input':str(f.resolve()),'results':{url:{'status':'network_error','url':url,'error':'timed out'}},'status':'complete'})
    calls=[]
    def success(batch,account,url,timeout,expected_title=None):calls.append(url);return {'status':'saved_edition','source_url':url}
    monkeypatch.setattr(mod.upstream,'capture_edition',success);r=mod.collect_batch(project,'xiaoma',f,retry_network=True)
    row=r['results'][url];assert len(calls)==1 and row['status']=='saved_edition' and row['attempts']==2 and row['attempt_history'][0]['error']=='timed out'

def test_valid_independent_receipt_reconciles_legacy_network_error(project,monkeypatch):
    f=prep(project,rows(1));url='https://www.amz123.com/t/1';base=project/'sources/xiaoma/public-index/cli-editions';content=b'verified author edition';(base/'texts').mkdir(parents=True);(base/'texts/x.txt').write_bytes(content)
    put(base/'receipt.json',{'account_key':'xiaoma','source_url':url,'title':'标题1','text_path':'texts/x.txt','body_sha256':mod.sha256(content).hexdigest(),'wechat_original':False})
    out=base/'progress';key=mod.sha256(str(f.resolve()).encode()).hexdigest()[:12];put(out/('xiaoma-'+key+'.json'),{'account':'xiaoma','input':str(f.resolve()),'results':{url:{'status':'network_error','url':url,'error':'timeout'}},'status':'complete'})
    monkeypatch.setattr(mod.upstream,'capture_edition',lambda *a,**k:pytest.fail('receipt should prevent a fetch'))
    r=mod.collect_batch(project,'xiaoma',f);v=r['results'][url];assert v['status']=='recovered_from_receipt' and v['attempts']==1 and v['body_sha256']==mod.sha256(content).hexdigest()

def test_corrupt_receipt_not_claimed_as_recovered(project,monkeypatch):
    f=prep(project,rows(1));url='https://www.amz123.com/t/1';base=project/'sources/xiaoma/public-index/cli-editions';(base/'texts').mkdir(parents=True);(base/'texts/x.txt').write_text('wrong',encoding='utf8')
    put(base/'receipt.json',{'account_key':'xiaoma','source_url':url,'title':'标题1','text_path':'texts/x.txt','body_sha256':'bad','wechat_original':False})
    out=base/'progress';key=mod.sha256(str(f.resolve()).encode()).hexdigest()[:12];put(out/('xiaoma-'+key+'.json'),{'account':'xiaoma','input':str(f.resolve()),'results':{url:{'status':'network_error','url':url,'error':'timeout'}},'status':'complete'})
    monkeypatch.setattr(mod.upstream,'capture_edition',lambda *a,**k:pytest.fail('no retry requested'))
    assert mod.collect_batch(project,'xiaoma',f)['results'][url]['status']=='network_error'

def test_restrictions_never_retried_even_if_mislabelled(project,monkeypatch):
    f=prep(project,rows(1,2,3));out=project/'sources/xiaoma/public-index/cli-editions/progress';key=mod.sha256(str(f.resolve()).encode()).hexdigest()[:12]
    results={f'https://www.amz123.com/t/{i}':{'status':status,'error':error} for i,status,error in [(1,'restricted','verification'),(2,'network_error','HTTP 429'),(3,'paid','paywall')]}
    put(out/('xiaoma-'+key+'.json'),{'account':'xiaoma','input':str(f.resolve()),'results':results,'status':'complete'})
    monkeypatch.setattr(mod.upstream,'capture_edition',lambda *a,**k:pytest.fail('restricted item retried'))
    state=mod.collect_batch(project,'xiaoma',f,retry_network=True);assert state['results']['https://www.amz123.com/t/2']['attempts']==1

def test_valid_legacy_edition_reconciles_failed_url(project,monkeypatch):
    f=prep(project,rows(1));url='https://www.amz123.com/t/1';base=project/'sources/xiaoma/public-index';text=base/'amz123-column/texts/1.txt';text.parent.mkdir(parents=True);text.write_text('verified legacy edition',encoding='utf8')
    put(base/'amz123-column/archive.json',[{'account':'小马看跨境电商','title':'标题1','source_url':url,'text_path':'amz123-column/texts/1.txt','verification':'公开核对','wechat_source':False}])
    out=base/'cli-editions/progress';key=mod.sha256(str(f.resolve()).encode()).hexdigest()[:12];put(out/('xiaoma-'+key+'.json'),{'account':'xiaoma','input':str(f.resolve()),'results':{url:{'status':'network_error','url':url,'error':'timeout'}},'status':'complete'})
    monkeypatch.setattr(mod.upstream,'capture_edition',lambda *a,**k:pytest.fail('local record should prevent fetch'))
    result=mod.collect_batch(project,'xiaoma',f,retry_network=True)['results'][url];assert result['status']=='recovered_from_receipt' and result['proof_kind']=='legacy_record_computed_hash'

def test_retry_network_respects_persistent_site_stop(project,monkeypatch):
    f=prep(project,rows(1));url='https://www.amz123.com/t/1';out=project/'sources/xiaoma/public-index/cli-editions/progress';key=mod.sha256(str(f.resolve()).encode()).hexdigest()[:12]
    put(out/('xiaoma-'+key+'.json'),{'account':'xiaoma','input':str(f.resolve()),'results':{url:{'status':'network_error','url':url,'error':'timeout'}},'status':'complete'})
    put(project/'tools/wechat-public/site-stops'/(mod.sha256(b'www.amz123.com').hexdigest()[:24]+'.json'),{'host':'www.amz123.com','reason':'restricted'})
    monkeypatch.setattr(mod.upstream,'capture_edition',lambda *a,**k:pytest.fail('stopped site retried'))
    assert mod.collect_batch(project,'xiaoma',f,retry_network=True)['status']=='stopped_restriction'

def test_installed_retry_cli_recovers_receipt_without_network(project):
    from test_full_e2e import run
    f=prep(project,rows(1));url='https://www.amz123.com/t/1';base=project/'sources/xiaoma/public-index/cli-editions';content=b'local authentic edition fixture';(base/'texts').mkdir(parents=True);(base/'texts/recovered.txt').write_bytes(content)
    put(base/'receipt.json',{'account_key':'xiaoma','source_url':url,'title':'标题1','text_path':'texts/recovered.txt','body_sha256':mod.sha256(content).hexdigest(),'wechat_original':False})
    out=base/'progress';key=mod.sha256(str(f.resolve()).encode()).hexdigest()[:12];put(out/('xiaoma-'+key+'.json'),{'account':'xiaoma','input':str(f.resolve()),'results':{url:{'status':'network_error','url':url,'error':'timeout'}},'status':'complete'})
    p=run('--json','--batch',str(project),'sources','collect','--account','xiaoma','--input',str(f),'--retry-network','--timeout','45');assert p.returncode==0,p.stderr
    events=[json.loads(x) for x in p.stdout.splitlines()];assert events[0]['status']=='recovered_from_receipt' and events[0]['attempts']==1
