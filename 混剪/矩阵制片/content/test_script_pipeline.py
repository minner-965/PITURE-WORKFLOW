import json, os, sqlite3, tempfile, unittest
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
import store, script_pipeline as pipe, v2_batches as batches, publish_text

class QueueTests(unittest.TestCase):
 def test_single_review_when_paused_stops_at_qc(self):
  with closing(sqlite3.connect(':memory:')) as db, tempfile.TemporaryDirectory() as temp:
   db.row_factory=sqlite3.Row
   pipe.ensure(db)
   for key in ('older','requested'):
    pipe.enqueue(db,{'id':key},{'id':key,'status':'已通过','title_lines':[key],
       'approval':{'id':key,'text_hash':key}})
   db.commit()
   db.execute('CREATE TABLE script_batches(id TEXT PRIMARY KEY,data TEXT)')
   film={'sha256':'verified'}
   with patch.object(pipe,'DATA',Path(temp)),patch.object(pipe,'write_dashboard'),patch.object(pipe,'settings',return_value={}), \
        patch.object(batches,'approved'),patch.object(batches,'create_batch',return_value={'status':'待制作'}), \
        patch.object(batches,'render',return_value={'status':'已出片','items':[{'film':film}]}) as render, \
        patch.object(batches,'current_film_qc',return_value=True),patch.object(batches,'handoff') as handoff:
    self.assertFalse(pipe.step(db)['worked'])
    result=pipe.step(db,review_task_id='script-requested')
    self.assertEqual(result['task']['status'],'已出片待看片')
    self.assertEqual(render.call_args.args[1],'auto-requested')
    self.assertTrue(render.call_args.kwargs['enforce_qc'])
    self.assertEqual(db.execute("SELECT status FROM script_pipeline_tasks WHERE task_id='script-older'").fetchone()[0],'排队')
    self.assertFalse(pipe.step(db,review_task_id='script-requested')['worked'])
    handoff.assert_not_called()
 def test_factory_adapter_receives_exact_approved_master(self):
  import wave, hashlib, v2_video
  from types import SimpleNamespace
  with tempfile.TemporaryDirectory() as temp:
   folder=Path(temp);stage=folder/'stage';stage.mkdir();source=folder/'source.mp4';source.write_bytes(b'source')
   master=folder/'approved.wav'
   with wave.open(str(master),'wb') as w:
    w.setparams((1,2,24000,0,'NONE','not compressed'));w.writeframes(b'\0\0'*24000)
   proof=folder/'approved.json';proof.write_text('{}',encoding='utf8');music=folder/'music.m4a';music.write_bytes(b'music')
   a={'master':str(master),'master_sha256':store.sha(master),'evidence':str(proof),'evidence_sha256':store.sha(proof),'voice_identity':{'version':'test'}}
   def adapter(command,**kwargs):
    req=json.loads(Path(command[-1]).read_text(encoding='utf8'))
    self.assertEqual(req['narration'],str(master.resolve()));self.assertEqual(req['bgm'],str(music))
    self.assertEqual(req['music_sha256'],store.sha(music));self.assertEqual(req['music_bpm'],99)
    self.assertEqual(req['subtitles'][0]['first'],3);self.assertEqual(req['subtitles'][-1]['last'],20)
    self.assertEqual(req['shots'][0]['first'],0);self.assertEqual(req['shots'][-1]['last'],25)
    self.assertTrue(req['footage_frame_enabled']);self.assertEqual(req['shots'][0]['footage_title'],'食品生产现场')
    out=Path(req['output_file']);out.write_bytes(b'rendered')
    manifest=stage/'delivery.json';manifest.write_text(json.dumps({'stage':str(stage),'shots':[{'footageFrame':{'title':'食品生产现场'}}]}),encoding='utf8')
    subtitle=out.with_suffix('.srt');subtitle.write_text(v2_video.format_srt(req['subtitles']),encoding='utf8')
    return SimpleNamespace(returncode=0,stdout=(json.dumps({'type':'result','file':str(out),'sha256':store.sha(out),'manifest':str(manifest),'subtitle_file':str(subtitle)})+'\n').encode(),stderr=b'')
   shot={'file':str(source),'sha':store.sha(source),'start':0,'length':1,'available_duration':1,'source_duration':1,'label':None}
   with patch.object(v2_video.subprocess,'run',side_effect=adapter):
    result=v2_video._factory_render(folder,folder,['题','标题'],'题',['稿。'],[('稿。',str(master),.12,.8)],[shot],music=music,approved_narration=a,music_selection={'track_sha256':store.sha(music),'bpm_estimate':99})
   self.assertEqual(result['voice_evidence'],str(proof));self.assertEqual(result['voice_identity'],a['voice_identity'])
   self.assertTrue(result['footage_frame_required']);self.assertEqual(result['shots'][0]['footageFrame']['title'],'食品生产现场')
 def test_local_spoken_segments_keep_words_and_cue_boundaries(self):
  from v2_video import _local_speech_segments, _local_cue_coverage, _company_sentence
  cues=[('甲，乙。',None,0,4),('我们能给建议。',None,4,8)]
  result=_local_speech_segments(cues)
  self.assertEqual(''.join(''.join(x['text'].split()) for x in result),'甲乙我们能给建议')
  self.assertEqual(result[0]['start'],0);self.assertEqual(result[-1]['end'],8)
  self.assertTrue(all(0 < x['end']-x['start'] <= 5.2 for x in result))
  self.assertEqual(_local_cue_coverage({'start':3,'end':5},cues),([0,1],True))
  self.assertEqual(_local_cue_coverage({'start':0,'end':3},cues),([0],False))
  self.assertFalse(_company_sentence('选代工厂前要问对方有没有生产资质？'))
  self.assertFalse(_company_sentence('你用同一种成分做自己的品牌。'))
  self.assertTrue(_company_sentence('香港万物荟保健食品工厂做跨境电商十多年。'))
  self.assertTrue(_company_sentence('我们能给你建议。'))

 def test_local_pick_only_uses_owned_for_company_claims(self):
  import v2_video
  external={'id':'external','file':'E:/网络素材/shot.mp4','sha':'a','start':0,'end':10,'text':'胶囊食品生产包装','positive_description':'胶囊食品生产包装',
            'source_kind':'external','visual_frames':[{}, {}, {}]}
  owned={'id':'owned','file':'E:/自有工厂/shot.mp4','sha':'b','start':0,'end':10,'text':'车间人员操作','positive_description':'车间人员操作',
         'source_kind':'owned','visual_frames':[{}, {}, {}]}
  with patch.object(v2_video,'eligible_factory_sha',return_value=True):
   item,_=v2_video._local_pick({'line':'我们的工厂','_own_required':True},{'a':external,'b':owned},4,lambda *a:True,'胶囊')
   self.assertEqual(item['id'],'owned')
   with self.assertRaisesRegex(ValueError,'本地已核画面不足'):
    v2_video._local_pick({'line':'我们的工厂','_own_required':True},{'a':external},4,lambda *a:True,'胶囊')
   a={**external,'positive_description':'生产线封口','verified_context':'已核胶囊生产线'}
   b={**owned,'positive_description':'生产线封口','verified_context':'已核胶囊生产线'}
   item,_=v2_video._local_pick({'line':'客户如何选择品牌'}, {'a':a,'b':b},4,lambda *a:True,'胶囊',
                              lambda x,*a:(1.0, '2026-01-01' if x['id']=='external' else '2026-12-01'))
   self.assertEqual(item['id'],'external')
   item,_=v2_video._local_pick({'line':'客户如何选择品牌'}, {'a':a,'b':b},4,lambda *a:True,'胶囊',reserve_owned=True)
   self.assertEqual(item['id'],'external')
   absent={**a,'positive_description':'没有看到胶囊','verified_context':''}
   with self.assertRaises(ValueError):
    v2_video._local_pick({'line':'胶囊'}, {'a':absent},4,lambda *a:True,'胶囊')
   related={**a,'positive_description':'人员称量原料','verified_context':'已核食品原料称量'}
   picked,_=v2_video._local_pick({'line':'顾客如何选择','_ingredient_context':True},{'a':related},4,lambda *a:True,'胶囊')
   self.assertEqual(picked['_match_context'],'原料环节')
   with self.assertRaises(ValueError):
    v2_video._local_pick({'line':'这款胶囊卖得好','_ingredient_context':True},{'a':related},4,lambda *a:True,'胶囊')
   absent={**a,'positive_description':'生产线设备','verified_context':'没有看到胶囊'}
   with self.assertRaises(ValueError):
    v2_video._local_pick({'line':'胶囊'}, {'a':absent},4,lambda *a:True,'胶囊')

 def test_cleaned_clip_uses_verified_original_parent(self):
  import v2_video
  with tempfile.TemporaryDirectory() as temp:
   root=Path(temp);source=root/'source.mp4';source.write_bytes(b'original');clean=root/'clean.mp4';clean.write_bytes(b'clean')
   proof={'policy':'shot-cleanup-v2','source_path':str(source),'source_sha256':store.sha(source),'start_seconds':0}
   (root/'食品生产素材内容核查.json').write_text(json.dumps({'items':[{'sha256':store.sha(clean),'file':str(clean),'automatic_verification':{'cleanup':proof}}]},ensure_ascii=False),encoding='utf8')
   with patch.object(v2_video,'DATA',root),patch('source_caption_guard.verify_auto_cleanup') as verify:
    parent,offset=v2_video._parent_source(clean,store.sha(clean))
   self.assertEqual(parent,store.sha(source));self.assertEqual(offset,0);verify.assert_called_once()

 def test_unlinked_duplicate_images_are_not_distinct_scenes(self):
  from v2_video import _near_duplicate_frames
  a=[bytes([v])*4096 for v in (40,60,80)]
  self.assertTrue(_near_duplicate_frames(a,[bytes([v])*4096 for v in (41,61,150)]))
  self.assertFalse(_near_duplicate_frames(a,[bytes([v])*4096 for v in (120,140,160)]))

 def test_stale_voice_retry_generates_new_film_without_overwriting_old(self):
  from contextlib import nullcontext
  with tempfile.TemporaryDirectory() as temp:
   folder=Path(temp).resolve();old=folder/'01-v.mp4';old.write_bytes(b'old film')
   item={'variant_id':'v','film':{'file':old.name,'sha256':store.sha(old),'voice':'真真','source_ranges':[]}}
   batch={'id':'b','name':'batch','status':'已出片','items':[item]}
   draft={'id':'v','title_lines':['题'],'lines':['稿']};ref={'v2':{'kind':'spoken'}}
   db=sqlite3.connect(':memory:')
   def fake_render(db,ref,draft,cfg,folder,*a,**kw):
    path=Path(folder)/'candidate.mp4';path.write_bytes(b'new film')
    subtitle=path.with_suffix('.srt');subtitle.write_text('1\n00:00:00,000 --> 00:00:01,000\n稿\n\n',encoding='utf8')
    return {'file':str(path),'sha256':store.sha(path),'voice':'真真','seconds':1,'rendered_at':'now','source_ranges':[],'subtitle_file':str(subtitle)}
   def identity(film):
    if film.get('file')==old.name:raise ValueError('旧音色需重做')
   with patch.object(batches,'load_batch',return_value=batch),patch.object(batches,'batch_folder',return_value=folder), \
        patch.object(batches,'settings',return_value={}),patch.object(batches,'approved',return_value=(ref,draft,{})), \
        patch.object(batches,'rotation_lock',side_effect=nullcontext),patch.object(batches,'rotation_voice',return_value='真真'), \
        patch.object(batches,'rotation_commit'),patch.object(batches,'save_batch'),patch.object(batches,'render_one',side_effect=fake_render), \
        patch('render.require_current_voice',side_effect=identity):
    batches.render(db,'b')
    sub=Path(item['film']['subtitle_file']);self.assertTrue(sub.is_file());self.assertEqual(store.sha(sub),item['film']['subtitle_sha256'])
    batches.render(db,'b')
    sub.write_text('tampered',encoding='utf8')
    with self.assertRaisesRegex(ValueError,'字幕文件缺失或指纹不符'): batches.render(db,'b')
   self.assertEqual(old.read_bytes(),b'old film');self.assertNotEqual(item['film']['file'],old.name)
   self.assertEqual((folder/item['film']['file']).read_bytes(),b'new film');db.close()
 def test_six_approvals_restart_and_one_bad_voice(self):
  with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
   root=Path(folder); dashboard=root/'dashboard'; delivery=type('Delivery',(),{})()
   delivery.open_ledger=lambda path:sqlite3.connect(':memory:')
   delivery.check_film=lambda *a:None
   delivery.handoff=lambda *a,**k:None
   qc=type('QC',(),{'check_film':staticmethod(lambda result,**kw:{'passed':False,'sha256':result['sha256'],'findings':[{'repair':'rerecord_line','line_index':0}]})})()
   with patch.object(store,'DATA',root),patch.object(store,'RULE_FILE',root/'rules.json'), \
        patch.object(pipe,'DATA',root),patch.object(batches,'DATA',root), \
        patch.dict(os.environ,{'MIXCUT_PIPELINE_DASHBOARD':str(dashboard)}), \
        patch.dict('sys.modules',{'delivery':delivery,'film_qc':qc}), \
        patch('render.require_current_voice',return_value={}), \
        patch.object(batches,'current_film_qc',side_effect=lambda film: bool((film.get('quality_check') or {}).get('passed') and (film.get('quality_check') or {}).get('sha256')==film.get('sha256'))), \
        patch.object(batches,'check_review',side_effect=lambda ref,variant,cfg:variant['approval']['text_hash']), \
        patch.object(publish_text,'validate',return_value={'title':'title','description':'desc','topics':[]}):
    db=store.connect();self.addCleanup(db.close);pipe.ensure(db);db.commit();cfg=store.settings(db)
    for i in range(6):
     ref={'id':'r'+str(i),'rev':0,'title':'ref','v2':{'kind':'spoken','variants':[]}}
     variant={'id':'v'+str(i),'stage':'ingredient','title_lines':['title',str(i)],'lines':['正文。'],
       'shots':['食品镜头'],'status':'已通过','approval':{'id':'a'+str(i),'status':'已通过','text_hash':'h'+str(i),'stage':'ingredient','policy':store.policy_key(cfg),'at':'2026'}}
     ref['v2']['variants'].append(variant)
     db.execute('INSERT INTO refs VALUES(?,?,?,?)',(ref['id'],0,'ref',store.dump({k:v for k,v in ref.items() if k not in ('id','rev')})))
     pipe.enqueue(db,ref,variant)
    db.commit();self.assertEqual(len(pipe.status(db)['tasks']),6);pipe.toggle(db,True)
    calls=[]
    def fake_render_one(db,ref,variant,cfg,folder=None,reserved=None,model=None,voice=None,music_identity=None,**kw):
     self.assertEqual(os.environ.get('MIXCUT_GPU_WAIT_SECONDS'),'8')
     calls.append(variant['id']);
     if kw.get('on_stage'):kw['on_stage']('配音');kw['on_stage']('补素材','搜索 测试词')
     if variant['id']=='v1' and calls.count('v1')==1:raise TimeoutError('网络超时')
     if variant['id']=='v2':raise ValueError('配音待处理：第1句')
     target=Path(folder)/'candidate.mp4';target.write_bytes(('fake-'+variant['id']).encode());
     quality={'passed':True,'sha256':store.sha(target)}
     if variant['id']=='v3' and calls.count('v3')==1:
      quality={'passed':False,'sha256':store.sha(target),'findings':[{'repair':'rerecord_line','line_index':0}]}
     if variant['id']=='v3' and calls.count('v3')==2:
      self.assertEqual(kw['repair']['line_seeds'],{0:43})
     if variant['id']=='v4' and calls.count('v4')==1:
      quality={'passed':False,'sha256':store.sha(target),'findings':[{'repair':'replace_shot','shot_index':0}]}
     if variant['id']=='v4' and calls.count('v4')==2:
      self.assertEqual(kw['repair']['shot_indices'],[0])
     return {'file':str(target),'sha256':store.sha(target),'seconds':1,'voice':voice,'rendered_at':batches.now(),'source_ranges':[],'quality_check':quality}
    original=batches.render; crash=[True]
    def interrupted(*args,**kwargs):
     value=original(*args,**kwargs)
     if crash[0]:crash[0]=False;raise RuntimeError('模拟进程中断')
     return value
    # Simulate a process dying during its first recorded attempt.
    db.execute("UPDATE script_pipeline_tasks SET status='配音',attempts=1 WHERE approval_id='a0'");db.commit()
    with patch.object(batches,'render_one',side_effect=fake_render_one),patch.object(batches,'render',side_effect=interrupted):
     first=pipe.step(db);self.assertEqual(first['task']['status'],'排队');self.assertEqual(first['task']['attempts'],1);db.close()
     db=store.connect();self.addCleanup(db.close)
     for _ in range(12):
      if not pipe.step(db)['worked']:break
     waiting=pipe.status(db); self.assertEqual(waiting['counts']['排队'],1); self.assertEqual(waiting['counts']['已送收件'],4)
     db.execute("UPDATE script_pipeline_tasks SET next_at='' WHERE status='排队'"); db.commit(); pipe.step(db)
    self.assertNotIn('MIXCUT_GPU_WAIT_SECONDS',os.environ)
    state=pipe.status(db);counts=state['counts']
    self.assertEqual(counts['已送收件'],5);self.assertEqual(counts['待处理'],1)
    self.assertEqual(calls.count('v0'),1);self.assertEqual(calls.count('v2'),1);self.assertEqual(calls.count('v1'),2);self.assertEqual(calls.count('v3'),2);self.assertEqual(calls.count('v4'),2)
    self.assertEqual(db.execute('select count(*) from script_batches').fetchone()[0],6)
    self.assertEqual(len(list(dashboard.glob('*.json'))),6)
    self.assertTrue(any('搜索 测试词' in t['log_tail'] for t in state['tasks']))
    task=next(x for x in state['tasks'] if x['status']=='已送收件')
    native=root/'publishing.sqlite3'
    with closing(sqlite3.connect(native)) as p:
     p.execute('create table PublishTasks(Platform text,Status text,Error text,BatchKey text)')
     p.execute('insert into PublishTasks values(?,?,?,?)',('抖音','published','',task['batch_id']));p.commit()
    with patch.dict(os.environ,{'MIXCUT_CONTENT_NATIVE_DB':str(native)}):
     published=pipe.status(db); self.assertEqual(published['counts']['已发布'],1)
     self.assertEqual(next(x for x in published['tasks'] if x['task_id']==task['task_id'])['outputs']['publishing'][0]['platform'],'抖音')
    pipe.action(db,task['task_id'],'cancel')
    self.assertEqual(pipe.status(db)['retractions'][0]['batch_id'],task['batch_id'])
    pipe.retracted(db,task['task_id']);self.assertEqual(pipe.status(db)['retractions'],[])
    db.close()

 def test_approval_enqueues_once_and_rejection_retracts(self):
  import studio
  with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
   root=Path(d)
   with patch.object(store,'DATA',root),patch.object(store,'RULE_FILE',root/'rules.json'), \
        patch.object(pipe,'DATA',root),patch.dict(os.environ,{'MIXCUT_PIPELINE_DASHBOARD':str(root/'dash')}), \
        patch.object(studio,'state',return_value={}),patch.object(batches,'check_review',side_effect=lambda ref,variant,cfg:batches.script_hash(variant)):
    db=store.connect();self.addCleanup(db.close)
    variant={'id':'v','stage':'ingredient','title_lines':['上','下'],'lines':['正文。'],'status':'待审批'}
    ref={'title':'来源','v2':{'kind':'spoken','variants':[variant]}}
    db.execute('insert into refs values(?,?,?,?)',('r',0,'来源',store.dump(ref)));db.commit()
    with patch.object(studio,'save_ref',side_effect=ValueError('模拟保存失败')):
     with self.assertRaises(ValueError):studio.dispatch(db,{'action':'v2-approve','id':'r','rev':0,'variant':'v'},None)
    self.assertEqual(len(pipe.status(db)['tasks']),0)
    studio.dispatch(db,{'action':'v2-approve','id':'r','rev':0,'variant':'v'},None)
    self.assertEqual(len(pipe.status(db)['tasks']),1)
    saved=store.load_ref(db,'r'); approval=saved['v2']['variants'][0]['approval']['id']
    with self.assertRaises(ValueError):pipe.enqueue_existing(db,'r','v','wrong')
    pipe.enqueue_existing(db,'r','v',approval); self.assertEqual(store.load_ref(db,'r')['rev'],1)
    studio.dispatch(db,{'action':'v2-approve','id':'r','rev':1,'variant':'v'},None)
    self.assertEqual(len(pipe.status(db)['tasks']),1)
    studio.dispatch(db,{'action':'v2-reject','id':'r','rev':2,'variant':'v'},None)
    self.assertEqual(pipe.status(db)['tasks'][0]['status'],'已取消')
    self.assertTrue(list((root/'dash').glob('*.json')))
    db.close()

 def test_inflight_recovery_is_prioritized_over_older_queue(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);db=sqlite3.connect(root/'db.sqlite3');db.row_factory=sqlite3.Row
   db.execute('create table refs(id text,data text)');db.execute('create table script_batches(id text,data text)')
   pipe.ensure(db)
   with db:
    db.execute('update script_pipeline_options set enabled=1')
    for name,status in [('old','排队'),('interrupted','配音')]:
     db.execute("insert into script_pipeline_tasks(task_id,ref_id,variant_id,approval_id,text_hash,title,status,attempts,created_at,updated_at) values(?,?,?,?,?,?,?,?,?,?)",
      (name,'r',name,name,'h',name,status,1 if status=='配音' else 0,'1' if name=='old' else '2','1'))
   batch={'status':'已送收件目录','items':[{'film':{'sha256':'x','quality_check':{'passed':True,'sha256':'x'}}}]}
   with patch.object(pipe,'DATA',root),patch.dict(os.environ,{'MIXCUT_PIPELINE_DASHBOARD':str(root/'dash')}), \
        patch.object(pipe,'settings',return_value={}),patch.object(batches,'approved'),patch.object(batches,'create_batch',return_value=batch):
    result=pipe.step(db)
   self.assertEqual(result['task']['task_id'],'interrupted');self.assertEqual(result['task']['attempts'],1)
   db.close()

 def test_gpu_wait_is_bounded_for_queue_and_restored(self):
  import gpu_slot, time
  with tempfile.TemporaryDirectory() as d:
   folder=Path(d);lock=folder/'显卡占用.lock'
   lock.write_text(json.dumps({'pid':os.getpid(),'owner':'isolated-test','token':'other'}),encoding='utf8')
   before=os.environ.get('MIXCUT_GPU_WAIT_SECONDS');start=time.monotonic()
   with pipe.bounded_gpu_wait():
    self.assertEqual(os.environ['MIXCUT_GPU_WAIT_SECONDS'],'8')
    with self.assertRaises(TimeoutError):
     with gpu_slot.gpu_slot('queue-test',folder=folder,interval=.1):pass
   elapsed=time.monotonic()-start
   self.assertGreaterEqual(elapsed,7.5);self.assertLess(elapsed,10)
   self.assertEqual(os.environ.get('MIXCUT_GPU_WAIT_SECONDS'),before)
   self.assertEqual(json.loads(lock.read_text('utf8'))['token'],'other')

 def test_visual_gpu_timeout_propagates_for_fair_retry(self):
  import model, benchmark_vision
  closed=[]
  class Vision:
   def __init__(self,*args,**kwargs):pass
   def caption_shots(self,*args):raise TimeoutError('显卡占用')
   def close(self):closed.append(True)
  with patch.object(model.Model,'can_caption',new_callable=unittest.mock.PropertyMock,return_value=True),patch.object(benchmark_vision,'Vision',Vision):
   instance=model.Model()
   with self.assertRaises(TimeoutError):instance.caption_shots({},[])
   self.assertEqual(closed,[True]);self.assertIsNone(instance.vision)

 def test_text_model_gpu_released_before_voice_and_video(self):
  import v2_generation, v2_video
  order=[]
  class Model:
   def close(self): order.append('close')
  variant={'id':'v','title_lines':['题','目'],'lines':['正文。'],'shots':[''],'focus':'题'}
  ref={'id':'r','v2':{'kind':'spoken'}}
  def render(*args,**kwargs):
   self.assertEqual(order,['close']);return {'seconds':1}
  with patch('render.require_current_voice',return_value={}),patch.object(batches,'check_review'),patch.object(v2_generation,'generate_shots',side_effect=lambda *a:(order.append('generate') or ['混料'])),patch.object(v2_video,'render_variant',side_effect=render):
   with closing(sqlite3.connect(':memory:')) as db, patch.object(batches,'production_voice',return_value='真真'):
    batches.render_one(db,ref,variant,{},model=Model())
  self.assertEqual(order,['close'])

 def test_invalid_model_plan_falls_back_to_approved_words(self):
  import v2_generation,v2_video
  variant={'id':'v','stage':'ingredient','title_lines':['题','目'],'lines':['换供应商，原证明还能用吗？'],'shots':[''],'focus':'题'}
  ref={'id':'r','v2':{'kind':'spoken'}}
  class Model:
   def close(self):pass
  def rendered(db,ref,cfg,converted,*args,**kwargs):
   shot=converted['shots'][0]
   self.assertIn(variant['lines'][0],shot['description']);self.assertNotIn('证书',shot['description'])
   self.assertNotIn('label',shot);self.assertEqual(shot['stage'],'ingredient')
   return {'seconds':1}
  with patch('render.require_current_voice',return_value={}),patch.object(batches,'check_review'),patch.object(v2_generation,'generate_shots',side_effect=ValueError('虚构证书')),patch.object(v2_video,'render_variant',side_effect=rendered):
   with closing(sqlite3.connect(':memory:')) as db, patch.object(batches,'production_voice',return_value='真真'):
    batches.render_one(db,ref,variant,{},model=Model())

 def test_quality_proof_must_bind_current_sha(self):
  with tempfile.TemporaryDirectory() as d:
   path=Path(d)/'film.mp4';path.write_bytes(b'film');digest=store.sha(path)
   film={'sha256':digest,'bgm_enabled':True,'cues':[{}],'subtitles':[{}],'shots':[{}]}
   draft={'lines':['稿。'],'title_lines':['标题','第二行']}; fake=type('QC',(),{})()
   fake.check_film=lambda *a,**k:{'passed':True,'sha256':'wrong','findings':[]}
   with patch.dict('sys.modules',{'film_qc':fake}):
    with self.assertRaises(ValueError):batches.ensure_film_quality(film,path,draft,{})
    fake.check_film=lambda *a,**k:{'passed':True,'sha256':digest,'findings':[]}
    self.assertTrue(batches.ensure_film_quality(film,path,draft,{}))
    # A bare old-style passed/SHA report has no current mix-policy evidence.
    self.assertTrue(batches.ensure_film_quality(film,path,draft,{}))

if __name__=='__main__':unittest.main()
