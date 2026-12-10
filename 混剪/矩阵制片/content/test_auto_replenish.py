import hashlib, json, os, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import factory_replenish as f
import network_shots as n
import source_caption_guard as guard

class AutoReplenish(unittest.TestCase):
    def test_long_sections_cover_original_timeline(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); clip=root/'long.mp4'
            import subprocess
            subprocess.run([str(f.BIN/'ffmpeg.exe'),'-v','error','-f','lavfi','-i',
                            'testsrc2=size=64x64:rate=10:duration=13','-an',
                            '-c:v','libx264','-pix_fmt','yuv420p',str(clip)],check=True)
            parts=f._split_long_shots([{'file':clip.name,'start':8.,'end':21.}],root)
            self.assertEqual(len(parts),2)
            self.assertEqual(parts[0]['start'],8.)
            self.assertEqual(parts[0]['end'],parts[1]['start'])
            self.assertEqual(parts[-1]['end'],21.)
            self.assertTrue(all((root / part['file']).is_file() and
                                part['end']-part['start']<=11.5 for part in parts))

    def test_short_adjacent_shots_require_continuity(self):
        shots=[{'file':'first.mp4','start':0.,'end':.9}, {'file':'second.mp4','start':.9,'end':1.8}]
        with tempfile.TemporaryDirectory() as tmp:
            def run(cmd, **kwargs):
                if '-y' in cmd: Path(cmd[-1]).write_bytes(b'joined')
                return SimpleNamespace(returncode=0, stderr='')
            with patch.object(f.subprocess,'run',side_effect=run):
                joined=f._join_adjacent_short_shots(shots,Path(tmp)/'parent.mp4',tmp,'source')
            self.assertEqual(len(joined),1)
            self.assertEqual(joined[0]['joined_sources'],['first.mp4','second.mp4'])
            def discontinuity(cmd, **kwargs):
                if '-y' in cmd: Path(cmd[-1]).write_bytes(b'joined')
                return SimpleNamespace(returncode=0, stderr='pts_time:0.9')
            with patch.object(f.subprocess,'run',side_effect=discontinuity):
                separate=f._join_adjacent_short_shots(shots,Path(tmp)/'parent.mp4',tmp,'source')
            self.assertEqual(separate,shots)

    def test_three_frames_required(self):
        class Model:
            def caption_shots(self,*args):return ['是：食品混料']*2
            def close(self):pass
        with tempfile.TemporaryDirectory() as tmp,patch.object(n,'DATA',Path(tmp)):
            item={'file':'a.mp4','sha':'a','start':0,'end':2,'text':'食品混料'}
            self.assertEqual(n.verify_visual('食品混料',[item],1,model_factory=Model),[])

    @staticmethod
    def observed(path, ident, description, kind='owned', start=0., end=4.):
        return {'id':ident,'sha':ident,'file':str(path),'text':description,'positive_description':description,
                'verified_context':'','source_kind':kind,'visual_frames':[{}, {}, {}],'start':start,'end':end}

    def test_factory_claim_never_uses_external_or_invents_credentials(self):
        import v2_video as v
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); owned=root/'owned.mp4';owned.write_bytes(b'owned');net=root/'external.mp4';net.write_bytes(b'external')
            items={'a':self.observed(owned,'a','食品粉料混料'),'b':self.observed(net,'b','食品粉料混料','external')}
            with patch.object(v,'eligible_factory_sha',return_value=True):
                choice,_=v._local_pick({'line':'万物荟工厂生产','_own_required':True},items,1,lambda *args:True,'粉料')
                self.assertEqual(choice['id'],'a')
                with self.assertRaises(ValueError):v._local_pick({'line':'万物荟工厂生产','_own_required':True},{'b':items['b']},1,lambda *args:True,'粉料')

    def test_external_origin_metadata_cannot_masquerade_as_owned(self):
        import v2_video as v
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)/'万物荟工厂';folder.mkdir();clip=folder/'混料.mp4';clip.write_bytes(b'clip')
            (folder/'来源.json').write_text(json.dumps({'来源':'小红书'}),encoding='utf8')
            item=self.observed(clip,'x','食品粉料混料')
            self.assertTrue(v._external_shot(item))
            with self.assertRaises(ValueError):v._local_pick({'line':'万物荟工厂生产','_own_required':True},{'x':item},1,lambda *a:True,'粉料')

    def test_adjacent_source_reuse_is_rejected_without_network(self):
        import sqlite3,v2_video as v
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp);clip=folder/'硬胶囊.mp4';clip.write_bytes(b'clip')
            digest=hashlib.sha256(b'clip').hexdigest();item=self.observed(clip,digest,'硬胶囊制作',end=5.)
            db=sqlite3.connect(':memory:');db.execute('create table refs(id text)')
            with patch('visual_index.refresh_assets',return_value={}),patch('visual_index.local_visual_catalog',return_value={'x':item}),patch.object(n,'discover') as discover,patch.object(f,'auto_find') as search:
                with self.assertRaisesRegex(ValueError,'本地已核画面不足'):
                    v.render_variant(db,{'v2':{'kind':'fixed','duration':2}},{},
                      {'title_lines':['标题','副题'],'shots':[{'description':'硬胶囊制作','duration':1},{'description':'硬胶囊制作','duration':1}]},folder)
                discover.assert_not_called();search.assert_not_called()
            db.close()

    def test_replenishment_checkpoint_reuses_round_and_stops_at_two(self):
        import sqlite3
        import v2_video as video
        from contextlib import closing
        spec = {'line': '这条粉的营养表上每份是什么意思'}
        with closing(sqlite3.connect(':memory:')) as db, patch.object(f, 'replenish_batch', side_effect=[
                {'verification_required': True},
                {'phase': 'completed'},
                {'phase': 'completed'},
        ]) as replenish:
            with self.assertRaises(video.MaterialVerificationRequired):
                video._replenish_round(db,'approval',spec,'粉剂','缺料',None)
            self.assertTrue(video._replenish_round(db,'approval',spec,'粉剂','缺料',None))
            self.assertTrue(video._replenish_round(db,'approval',spec,'粉剂','缺料',None))
            self.assertFalse(video._replenish_round(db,'approval',spec,'粉剂','缺料',None))
            first, resumed, second = [call.kwargs for call in replenish.call_args_list]
            self.assertEqual(first['job_id'],resumed['job_id'])
            self.assertFalse(set(first['keywords']) & set(second['keywords']))

    def test_lab_query_requires_observed_lab_and_instrument(self):
        import v2_video as v
        pack=self.observed('pack.mp4','p','包装检测')
        lab=self.observed('lab.mp4','l','实验室色谱仪进样检测')
        with self.assertRaises(ValueError):v._local_pick({'description':'实验室色谱仪进样检测'},{'p':pack},1,lambda *a:True,'')
        self.assertEqual(v._local_pick({'description':'实验室色谱仪进样检测'},{'p':pack,'l':lab},1,lambda *a:True,'')[0]['id'],'l')

    def test_recent_ranges_and_equal_candidates_prefer_older_use(self):
        import sqlite3,v2_video as v
        db=sqlite3.connect(':memory:');db.execute('create table script_batches(data text)')
        data={'items':[{'film':{'rendered_at':t,'source_ranges':[{'parent':h,'start':0,'end':3}]}} for h,t in [('a','2026-12-01'),('b','2026-12-02')]]}
        db.execute('insert into script_batches values(?)',(json.dumps(data),));recent=v._recent_ranges(db)
        items={x:self.observed(x+'.mp4',x,'食品粉料混料') for x in ('a','b')}
        def ranking(item,*args):return 1.0,next(r['used_at'] for r in recent if r['parent']==item['sha'])
        self.assertEqual(v._local_pick({'description':'粉料混料'},items,1,lambda *a:True,'粉料',ranking)[0]['id'],'a');db.close()

    def test_excluded_candidate_never_downloaded(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            search=lambda keyword,platform:{'items':[{'id':'123','url':'https://www.douyin.com/video/123','desc':'食品混料'}],'error':None}
            with patch.object(f,'DATA',root), patch.object(f,'fetch') as fetch:
                result=f.auto_find(None,'食品混料',1,search_fn=search,cleanup_fn=lambda *a,**k:None,exclude_source_ids=['123'])
                self.assertFalse(result['accepted']);fetch.assert_not_called()

    def test_purge_deletes_only_fully_rejected_originals(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); data=root/'data'; archive=root/'archive'; network=root/'network'
            sha_='a'*64; run=data/'自动补素材'/'r1'; (run/sha_).mkdir(parents=True); (run/sha_/'shot.mp4').write_bytes(b'x')
            archive.mkdir(); (archive/(sha_+'.mp4')).write_bytes(b'v')
            db=sqlite3.connect(':memory:'); db.execute('CREATE TABLE refs(id TEXT PRIMARY KEY,data TEXT)')
            db.execute('INSERT INTO refs VALUES(?,?)',(sha_,json.dumps({'title':'t'})))
            report={'accepted':[],'rejected':[{'file':'s','reason':'动作不足'}],'report_path':str(run/'补充报告.json')}
            with patch.object(f,'DATA',data),patch.object(f,'ARCHIVE',archive),patch.object(f,'NETWORK',network):
                self.assertIsNone(f.purge_unusable_source(db,sha_,'u',{**report,'rejected':[{'file':'s','reason':'技术错误'}]}))
                self.assertIsNone(f.purge_unusable_source(db,sha_,'u',{**report,'accepted':[{'file':'k'}]}))
                self.assertTrue((archive/(sha_+'.mp4')).exists())
                note=f.purge_unusable_source(db,sha_,'u',report)
                self.assertEqual(note['reasons'],{'动作不足':1})
                self.assertFalse((archive/(sha_+'.mp4')).exists()); self.assertFalse((run/sha_).exists())
                hold=archive/f.QUARANTINE/sha_  # moved aside for 14 days, not deleted
                self.assertTrue((hold/('archive-'+sha_+'.mp4')).exists()); self.assertTrue((hold/'shots'/'shot.mp4').exists())
                self.assertIn('delete_after',note)
                self.assertTrue(f.purged_source(db,sha_))
                self.assertEqual(len((data/'补素材批次'/f.PURGED_LOG).read_text('utf-8').splitlines()),1)

    def test_throttled_keyword_is_deferred_and_others_continue(self):
        import material_search
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            def search(word,platform,limit=10):
                if word=='乙': return {'items':[],'error':'搜索接口未完成：RuntimeError'}
                return {'items':[{'id':'1','url':'https://www.douyin.com/video/1','desc':'工厂'}],'error':None}
            fetched=[]
            with patch.object(f,'DATA',root), patch.object(material_search,'search_material',side_effect=search), patch.object(material_search,'verification_status',return_value=[]), patch.object(material_search,'related_keywords',return_value=[]), patch.object(f,'connect',return_value=SimpleNamespace(close=lambda:None)), patch.object(f,'settings',return_value={}), patch('gpu_slot.yield_to_gpu_jobs'), patch.object(f,'fetch',side_effect=lambda db,url,*a:fetched.append(url) or []):
                r=f.replenish_batch(keywords=['甲','乙'],job_id='t1')
                self.assertEqual(r['phase'],'search_deferred'); self.assertIn('乙',r['error'])
                self.assertEqual(fetched,['https://www.douyin.com/video/1'])
                runs={x['keyword']:x for x in r['runs']}
                self.assertTrue(runs['甲']['searched']); self.assertFalse(runs['乙']['searched'])
                search_ok=lambda word,platform,limit=10:{'items':[],'error':None}
                with patch.object(material_search,'search_material',side_effect=search_ok):
                    r=f.replenish_batch(keywords=['甲','乙'],job_id='t1')
                self.assertEqual(r['phase'],'completed'); self.assertNotIn('error',r)

    def test_typed_keywords_expand_one_level_of_related_words(self):
        import material_search
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); searched=[]; asked=[]
            def related(word,known=()):
                asked.append(word); return ['甲代工'] if word=='甲' else []
            def search(word,platform,limit=10):
                searched.append(word); return {'items':[],'error':None}
            with patch.object(f,'DATA',root), patch.object(material_search,'search_material',side_effect=search), \
                 patch.object(material_search,'verification_status',return_value=[]), \
                 patch.object(material_search,'related_keywords',side_effect=related), \
                 patch.object(f,'connect',return_value=SimpleNamespace(close=lambda:None)), patch('gpu_slot.yield_to_gpu_jobs'):
                r=f.replenish_batch(keywords=['甲'],job_id='t2')
                self.assertEqual(asked,['甲']); self.assertEqual(searched,['甲','甲代工'])
                searched.clear(); f.replenish_batch(keywords=['进口大健康'],job_id='t3')
                self.assertEqual(searched,['进口大健康','跨境大健康']); asked.remove('进口大健康'); self.assertEqual(r['phase'],'completed')
                self.assertEqual([x.get('related_from') for x in r['runs']],[None,'甲'])
                r=f.replenish_batch(keywords=['甲'],job_id='t2')
                self.assertEqual(asked,['甲'])
                asked.clear(); f.replenish_batch(keywords=['乙'],job_id='render-x-1'); self.assertEqual(asked,[])

    def test_browser_profile_failure_is_downloaded_again_next_run(self):
        import material_search
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); calls=[]
            search=lambda word,platform,limit=10:{'items':[{'id':'1','url':'https://www.douyin.com/video/1','desc':'工厂'}],'error':None}
            def fetch(db,url,*a):
                calls.append(url)
                return [{'status':'失败','reason':'抖音固定浏览器档案操作未完成（TargetClosedError）'}] if len(calls)==1 else [{'status':'失败','reason':'该作品是图文'}]
            with patch.object(f,'DATA',root), patch.object(material_search,'search_material',side_effect=search),                  patch.object(material_search,'verification_status',return_value=[]), patch.object(material_search,'related_keywords',return_value=[]),                  patch.object(f,'connect',return_value=SimpleNamespace(close=lambda:None)), patch.object(f,'settings',return_value={}),                  patch('gpu_slot.yield_to_gpu_jobs'), patch.object(f,'fetch',side_effect=fetch):
                f.replenish_batch(keywords=['甲'],job_id='t4')
                path=root/'补素材批次'/'t4.json'; state=json.loads(path.read_text('utf8')); state['phase']='downloading'; path.write_text(json.dumps(state,ensure_ascii=False),'utf8')
                r=f.replenish_batch(keywords=['甲'],job_id='t4')
                self.assertEqual(len(calls),2); self.assertEqual(r['runs'][0]['results'][0]['reason'],'该作品是图文')
                f.replenish_batch(keywords=['甲'],job_id='t4'); self.assertEqual(len(calls),2)

    def test_cpu_screening_runs_first_and_gpu_cleanup_waits(self):
        import material_search, gpu_slot
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); calls=[]; order=[]
            items=[{'id':str(i),'url':f'https://www.douyin.com/video/{i}','desc':'工厂'} for i in (1,2)]
            search=lambda word,platform,limit=10:{'items':items,'error':None}
            def find(db,keyword,length,*,defer_gpu=False,downloaded_sources=None,**k):
                url=next(iter(downloaded_sources)); calls.append((url[-1],defer_gpu))
                if url.endswith('1') and defer_gpu: raise gpu_slot.GpuBusy('等显卡')
                return {'accepted':[],'rejected':[],'report_path':'r'}
            with patch.object(f,'DATA',root), patch.object(material_search,'search_material',side_effect=search),                  patch.object(material_search,'verification_status',return_value=[]), patch.object(material_search,'related_keywords',return_value=[]),                  patch.object(f,'connect',return_value=SimpleNamespace(close=lambda:None)), patch.object(f,'settings',return_value={}),                  patch.object(f,'fetch',side_effect=lambda db,url,*a:[{'status':'成功','id':'sha'+url[-1]}]),                  patch.object(f,'purged_source',return_value=None), patch.object(f,'purge_unusable_source',return_value=None),                  patch('gpu_slot.yield_to_gpu_jobs',side_effect=lambda *a:order.append('yield')), patch.object(f,'auto_find',side_effect=find):
                r=f.replenish_batch(keywords=['甲'],job_id='t5')
            self.assertEqual(sorted(calls[:2]),[('1',True),('2',True)]); self.assertEqual(calls[2:],[('1',False)]); self.assertEqual(order,['yield'])
            self.assertEqual(r['phase'],'completed'); self.assertEqual(len(r['runs'][0]['results']),2); self.assertNotIn('gpu_waiting',r)


    def test_search_verification_pauses_search_but_not_downloads(self):
        import material_search
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); fetched=[]; searched=[]; pending=[]
            def search(word,platform,limit=10):
                searched.append(word)
                if word=='乙': pending.append({'platform':'抖音'}); return {'items':[],'error':'抖音需要人工验证，已保留搜索进度'}
                return {'items':[{'id':'1','url':'https://www.douyin.com/video/1','desc':'工厂'}],'error':None}
            with patch.object(f,'DATA',root), patch.object(material_search,'search_material',side_effect=search),                  patch.object(material_search,'verification_status',side_effect=lambda:list(pending)), patch.object(material_search,'related_keywords',return_value=[]),                  patch.object(f,'connect',return_value=SimpleNamespace(close=lambda:None)), patch.object(f,'settings',return_value={}),                  patch('gpu_slot.yield_to_gpu_jobs'), patch.object(f,'fetch',side_effect=lambda db,url,*a:fetched.append(url) or []):
                r=f.replenish_batch(keywords=['甲','乙','丙'],job_id='t6')
            self.assertEqual(searched,['甲','乙']); self.assertEqual(fetched,['https://www.douyin.com/video/1'])
            self.assertEqual(r['phase'],'verification_required'); self.assertTrue(r['verification_required'])

    def test_works_are_screened_in_parallel_with_one_shared_model(self):
        import material_search, threading
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); models=[]; seen=set(); barrier=threading.Barrier(3,timeout=10)
            items=[{'id':str(i),'url':f'https://www.douyin.com/video/{i}','desc':'工厂'} for i in (1,2,3)]
            class Model:
                def __init__(self,**k): self.kwargs=k; self.closed=0; models.append(self)
                def close(self): self.closed+=1
            def find(db,keyword,length,*,model_factory=None,downloaded_sources=None,**k):
                model=model_factory(); model.close(); seen.add(id(model.model))
                barrier.wait()  # all three works are in flight at the same time
                return {'accepted':[],'rejected':[],'report_path':'r'}
            with patch.dict(os.environ,{'MIXCUT_REPLENISH_WORKERS':'3'}), patch.object(f,'Model',Model),                  patch.object(f,'DATA',root), patch.object(material_search,'search_material',return_value={'items':items,'error':None}),                  patch.object(material_search,'verification_status',return_value=[]), patch.object(material_search,'related_keywords',return_value=[]),                  patch.object(f,'connect',return_value=SimpleNamespace(close=lambda:None)), patch.object(f,'settings',return_value={}),                  patch.object(f,'fetch',side_effect=lambda db,url,*a:[{'status':'成功','id':'sha'+url[-1]}]),                  patch.object(f,'purged_source',return_value=None), patch.object(f,'purge_unusable_source',return_value=None),                  patch('gpu_slot.yield_to_gpu_jobs'), patch.object(f,'auto_find',side_effect=find):
                r=f.replenish_batch(keywords=['甲'],job_id='t7')
            self.assertEqual(len(models),1); self.assertEqual(models[0].kwargs,{'cpu_when_busy':True,'parallel':3})
            self.assertEqual(len(seen),1); self.assertEqual(models[0].closed,1)  # closed once, at the end of the batch
            self.assertEqual(sorted(x['url'][-1] for x in r['runs'][0]['results']),['1','2','3'])

    def test_shared_model_steps_aside_for_queued_gpu_jobs_and_returns_when_free(self):
        import gpu_slot
        class Vision:
            def __init__(self,on_gpu,events): self.on_gpu=on_gpu; self.proc=SimpleNamespace(poll=lambda:None); self.events=events
            def caption_shots(self,ref,shots): self.events.append('caption'); return ['x']
        class Model:
            def __init__(self): self.events=[]; self.vision=Vision(True,self.events); self.can_caption=True
            def close(self): self.events.append('close'); self.vision=None
            def start_vision(self):
                if self.vision is None: self.vision=Vision(not busy['held'] and not busy['waiting'],self.events); self.events.append('start')
            def caption_shots(self,ref,shots): self.events.append('caption'); return ['x']
        busy={'held':False,'waiting':True}
        with patch.object(gpu_slot,'others_waiting',side_effect=lambda:busy['waiting']),              patch.object(gpu_slot,'held_by_other',side_effect=lambda:busy['held']):
            shared=f.SharedVision(Model,check_every=0); model=shared.model
            shared.caption_shots({},[{}]); self.assertEqual(model.events,['close','start','caption'])
            self.assertFalse(model.vision.on_gpu)  # gave the GPU to the queued job, works on the CPU
            busy.update(held=True,waiting=False); model.events.clear()
            shared.caption_shots({},[{}]); self.assertEqual(model.events,['caption'])  # GPU still taken
            busy.update(held=False); model.events.clear()
            shared.caption_shots({},[{}]); self.assertEqual(model.events,['close','start','caption'])
            self.assertTrue(model.vision.on_gpu)
            shared.close(); self.assertIsNotNone(model.vision)  # auto_find's per-source close keeps it loaded
            shared.shutdown(); self.assertIsNone(model.vision)

if __name__=='__main__':unittest.main()


class FixedChoiceFrameTest(unittest.TestCase):
    """2026-12-09: dense frames answered with fixed choices; the code decides."""
    def line(self, kind, act, form='看不出', liquid='没有', desc='画面'):
        return f'类型={kind}｜动作={act}｜形态={form}｜液体={liquid}｜描述={desc}'

    def test_workshop_action_and_hand_display_are_usable(self):
        from factory_product_scope import classify_frames
        work = [self.line('生产车间实拍', '投料倒料', '粉末')] * 4 + [self.line('生产车间实拍', '人站着走路或讲话')] * 2
        self.assertTrue(classify_frames(work)['eligible'])
        self.assertEqual(classify_frames(work)['dosage_tags'], ['粉剂'])
        shown = [self.line('手拿产品展示或桌面摆拍', '人只看不动手', '软胶囊')] * 3
        result = classify_frames(shown)
        self.assertTrue(result['eligible']); self.assertEqual(result['stage_tags'], ['成品展示'])

    def test_vetoes_and_idle_frames(self):
        from factory_product_scope import classify_frames, NO_ACTION, EXCLUDED_SCENE, EXCLUDED_PRODUCT
        talk = [self.line('人对镜头讲话', '人站着走路或讲话')] * 3
        self.assertEqual(classify_frames(talk)['reason'], EXCLUDED_SCENE)
        cartoon = [self.line('动画插画或电脑图', '投料倒料', '粉末')] * 2 + [self.line('生产车间实拍', '投料倒料', '粉末')] * 4
        self.assertEqual(classify_frames(cartoon)['reason'], EXCLUDED_SCENE)
        liquid = [self.line('生产车间实拍', '装瓶', '液体', '有配液罐或液体灌装')] * 3
        self.assertEqual(classify_frames(liquid)['reason'], EXCLUDED_PRODUCT)
        idle = [self.line('生产车间实拍', '人站着走路或讲话', '粉末')] * 5 + [self.line('生产车间实拍', '称量', '粉末')]
        self.assertEqual(classify_frames(idle)['reason'], NO_ACTION)

    def test_legacy_answers_and_cleanup_proof_still_read(self):
        from factory_product_scope import classify_frames, frame_supports_production, enough_production
        legacy = ['是，可见证据：工作人员正在操作V型混合机混合粉料，食品车间'] * 3
        self.assertTrue(classify_frames(legacy)['eligible'])
        self.assertTrue(frame_supports_production(legacy[0]))
        self.assertTrue(enough_production([self.line('实验室实拍', '取样化验')] * 2 + [self.line('实验室实拍', '人只看不动手')]))
        self.assertFalse(frame_supports_production('否'))

    def test_dense_frames_cover_the_whole_shot(self):
        from network_shots import frame_times, evidence_frames
        times = frame_times(10, 16)
        self.assertEqual(len(times), 11); self.assertAlmostEqual(times[0], 10.3); self.assertAlmostEqual(times[-1], 15.7)
        self.assertEqual(len(frame_times(0, 1)), 3); self.assertEqual(len(frame_times(0, 60)), 12)
        self.assertEqual(evidence_frames([1, 4, 6, 9], 10), [1, 6, 9])
        self.assertEqual(evidence_frames([3, 7], 10), [0, 3, 7])


class SharedVisionFailureTest(unittest.TestCase):
    def test_a_failed_request_does_not_close_the_server_under_others(self):
        import factory_replenish
        events = []
        class Proc:
            def poll(self): return None
        class Vision:
            proc = Proc(); on_gpu = True
            def caption_shots(self, ref, shots):
                if ref.get('bad'): raise OSError(10054, 'reset')
                return ['ok']
        class FakeModel:
            can_caption = True
            def __init__(self): self.vision = Vision()
            def start_vision(self):
                if self.vision is None: self.vision = Vision(); events.append('start')
            def close(self): events.append('close'); self.vision = None
        shared = factory_replenish.SharedVision(FakeModel, check_every=10**9)
        with self.assertRaises(ValueError):
            shared.caption_shots({'bad': True}, [{}])
        self.assertEqual(events, [])  # nothing closed at the failure itself
        self.assertEqual(shared.caption_shots({}, [{}]), ['ok'])
        self.assertEqual(events, ['close', 'start'])  # restarted once, while idle

    def test_unreadable_frames_are_retried_then_left_out(self):
        import network_shots
        calls = []
        class Model:
            def caption_shots(self, ref, shots):
                calls.append(shots[0]['frame_time'])
                if shots[0]['frame_time'] > 9: raise ValueError('画面读取失败')
                return ['类型=生产车间实拍｜动作=压片｜形态=片剂｜液体=没有｜描述=压片机运转']
        out = network_shots._caption_parallel(Model(), {}, [1., 2., 3., 9.5])
        self.assertEqual(out[-1], ''); self.assertTrue(all(out[:3]))
        self.assertEqual(sum(1 for t in calls if t > 9), 2)


class GraphicSamplingTest(unittest.TestCase):
    def run_observe(self, answers):
        import shot_cleanup, benchmark_vision, json as _json, io
        from unittest.mock import patch
        asked = []
        class V:
            url = 'http://x'
            def __init__(self, *a): pass
            def start(self): pass
            def close(self): pass
        def urlopen(req, timeout=0):
            i = int(asked[-1])
            status = answers(i)
            body = {'choices':[{'message':{'content':_json.dumps(status)}}]}
            class R(io.BytesIO):
                def __enter__(s): return s
                def __exit__(s, *a): pass
            return R(_json.dumps(body).encode())
        def command(args, *a):
            asked.append(args[args.index('-i') + 1]); return b'jpg'
        with patch.object(benchmark_vision, 'Vision', V), patch.object(shot_cleanup, 'command', command), \
             patch('urllib.request.urlopen', urlopen), patch('gpu_slot.gpu_slot'):
            return shot_cleanup.observe_graphics([str(i) for i in range(100)]), asked

    def test_stray_answers_do_not_reject_and_frames_are_sampled(self):
        obs, asked = self.run_observe(lambda i: {'status':'uncertain'} if i == 24 else
                                      {'status':'present','kind':'arrow','box':[.1,.1,.2,.2]} if i == 48 else {'status':'absent'})
        self.assertTrue(all(o['status'] == 'absent' for o in obs))
        self.assertLess(len(asked), 12)

    def test_sustained_overlay_is_observed_frame_by_frame(self):
        box = {'status':'present','kind':'circle','box':[.4,.4,.5,.5]}
        obs, asked = self.run_observe(lambda i: box if 30 <= i <= 50 else {'status':'absent'})
        self.assertEqual([i for i, o in enumerate(obs) if o['status'] == 'present'], list(range(30, 51)))
        self.assertEqual(obs[24]['status'], 'absent'); self.assertEqual(obs[60]['status'], 'absent')


class OffFormatFrameTest(unittest.TestCase):
    def test_one_off_format_frame_does_not_drop_the_shot_to_the_old_path(self):
        from factory_product_scope import classify_frames
        line = '类型=生产车间实拍｜动作=压片｜形态=片剂｜液体=没有｜描述=压片机运转'
        result = classify_frames([line, line, '画面中有一台机器', line, line])
        self.assertTrue(result['eligible']); self.assertEqual(result['production_count'], 4)


class FunnelAlarmTest(unittest.TestCase):
    def test_batch_pauses_when_judged_shots_never_register(self):
        import material_search
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); purged=[]
            items=[{'id':str(i),'url':f'https://www.douyin.com/video/{i}','desc':'工厂'} for i in range(1,7)]
            class Model:
                def __init__(self,**k): pass
                def close(self): pass
            def find(db,keyword,length,**k):  # every shot passes the judge, then fails cleanup
                return {'accepted':[],'rejected':[{'file':'s%d'%i,'reason':'字处理不了','detail':'VSR failed'} for i in range(4)],'report_path':'r'}
            with patch.dict(os.environ,{'MIXCUT_REPLENISH_WORKERS':'1'}), patch.object(f,'FUNNEL_ALARM',5), patch.object(f,'Model',Model), \
                 patch.object(f,'DATA',root), patch.object(material_search,'search_material',return_value={'items':items,'error':None}), \
                 patch.object(material_search,'verification_status',return_value=[]), patch.object(material_search,'related_keywords',return_value=[]), \
                 patch.object(f,'connect',return_value=SimpleNamespace(close=lambda:None)), patch.object(f,'settings',return_value={}), \
                 patch.object(f,'fetch',side_effect=lambda db,url,*a:[{'status':'成功','id':'sha'+url[-1]}]), \
                 patch.object(f,'purged_source',return_value=None), patch.object(f,'purge_unusable_source',side_effect=lambda *a:purged.append(1)), \
                 patch('gpu_slot.yield_to_gpu_jobs'), patch.object(f,'auto_find',side_effect=find):
                r=f.replenish_batch(keywords=['甲'],job_id='t9')
            self.assertEqual(r['phase'],'funnel_alarm'); self.assertIn('字处理不了',r['error'])
            self.assertLess(len(r['runs'][0]['results']),6)  # stopped before finishing every work
            self.assertEqual(r['funnel']['registered'],0); self.assertGreaterEqual(r['funnel']['passed_visual'],5)
