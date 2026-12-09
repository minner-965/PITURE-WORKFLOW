import hashlib, json, tempfile, unittest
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
            self.assertEqual(calls,[('1',True),('2',True),('1',False)]); self.assertEqual(order,['yield'])
            self.assertEqual(r['phase'],'completed'); self.assertEqual(len(r['runs'][0]['results']),2); self.assertNotIn('gpu_waiting',r)


if __name__=='__main__':unittest.main()
