import tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import material_search as m

class SearchTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.state=patch.object(m,'STATE_DIR',Path(self.tmp.name));self.state.start();self.addCleanup(self.state.stop)
    def test_challenge_notifies_once_other_platform_and_recovers(self):
        ok={'items':[{'id':'123','url':'https://www.xiaohongshu.com/explore/123','desc':'工厂'}]}
        with patch.object(m,'INTERVAL_SECONDS',0),patch.object(m,'_browser',side_effect=[{'search_nil_info':['verify_check']},ok,{'items':[]}]) as browser:
            self.assertIn('验证',m.search_material('工厂','抖音')['error'])
            self.assertIn('验证',m.search_material('工厂','抖音')['error'])
            self.assertEqual(browser.call_count,1)
            events=m.claim_verification_events();self.assertEqual(len(events),1)
            self.assertEqual(m.claim_verification_events(),[])
            with patch.object(m.time,'time',return_value=m.time.time()+7201):
                self.assertEqual(len(m.claim_verification_events()),1)
            self.assertEqual(len(m.verification_status()),1)
            with patch.object(m.subprocess,'Popen') as launch:
                launch.return_value.pid=1234
                self.assertEqual(m.open_verification_window('抖音')['event_id'],events[0]['id'])
                self.assertEqual(launch.call_args.args[0][-2:],['--verify','抖音'])
            self.assertEqual(m.search_material('工厂','小红书')['items'],ok['items'])
            self.assertTrue(m.resume_verification('抖音')['resolved'])
            self.assertEqual(m.verification_status(),[])
    def test_pacing_is_persistent_across_calls(self):
        with patch.object(m,'_browser',return_value={'items':[]}),patch.object(m.time,'sleep') as wait:
            m.search_material('a','抖音');m.search_material('b','小红书')
            self.assertGreater(wait.call_args.args[0],29)
    def test_browser_error_is_not_a_successful_resume(self):
        with patch.object(m,'INTERVAL_SECONDS',0),patch.object(m,'_browser',side_effect=[{'search_nil_info':['verify_check']}, {'error':'window busy'}]):
            m.search_material('a','抖音')
            self.assertFalse(m.resume_verification('抖音')['resolved'])
            self.assertEqual(len(m.verification_status()),1)

    def test_no_limit_requests_every_page(self):
        with patch.object(m,'INTERVAL_SECONDS',0),patch.object(m,'_browser',return_value={'items':[]}) as browser:
            m.search_material('工厂','抖音',limit=None)
            self.assertEqual(browser.call_args.args[2],m.ALL_PAGES)
    def test_all_pages_request_ignores_one_page_verification_replay(self):
        import json
        with patch.object(m,'INTERVAL_SECONDS',0),patch.object(m,'_browser',return_value={'items':[{'id':'2'}]}) as browser:
            with m._db() as db:
                db.execute('INSERT INTO resolved_search VALUES(?,?,?)',('抖音','工厂',json.dumps({'items':[{'id':'1'}]})));db.commit()
            self.assertEqual(m.search_material('工厂','抖音',limit=None)['items'],[{'id':'2'}])
            self.assertEqual(browser.call_args.args[2],m.ALL_PAGES)
    def test_challenge_keeps_pages_found_before_it(self):
        with patch.object(m,'INTERVAL_SECONDS',0),patch.object(m,'_browser',return_value={'items':[{'id':'1'}],'search_nil_info':['verify_check']}):
            r=m.search_material('工厂','抖音',limit=None)
            self.assertEqual(r['items'],[{'id':'1'}]); self.assertIn('验证',r['error']); self.assertEqual(len(m.verification_status()),1)

    def test_empty_search_response_checks_page_for_challenge(self):
        import fixed_douyin
        def challenged(*a,**k): raise fixed_douyin.MaterialChallenge('抖音要求人工验证')
        with patch.object(fixed_douyin,'call',side_effect=challenged):
            self.assertTrue(m._search_page_challenged('工厂'))
        with patch.object(fixed_douyin,'call',side_effect=ValueError('抖音固定浏览器档案暂时不可用')):
            self.assertFalse(m._search_page_challenged('工厂'))
        with patch.object(fixed_douyin,'call',return_value={}):
            self.assertFalse(m._search_page_challenged('工厂'))

    def test_related_words_keep_factory_words_of_our_products(self):
        keep=['大健康食品代加工','功能性食品厂家','山东益生菌oem代加工','小批量保健品代工','大健康工厂视频','药食同源食品厂家']
        drop=['口服液生产流程','饮料厂生产流程揭秘','广东饮料加工厂招聘','保健食品代工价格','生酮咖啡制作','酸菜工厂',
              '制药厂地址在哪','益生菌代餐粉配方','保健品一件代发','祛湿茶代工源头工厂','保健食品工厂','12月食品代工新规','食品添加剂生产管理办法','功能性食品生产标准','食品采购厂家']
        for w in keep: self.assertTrue(m.related_word_allowed(w,{'保健食品工厂'}),w)
        for w in drop: self.assertFalse(m.related_word_allowed(w,{'保健食品工厂'}),w)

    def test_keyword_split_and_recombine(self):
        self.assertEqual(m.keyword_variants('保健食品工厂'),['跨境保健食品工厂','跨境保健食品','保健食品工厂','保健食品'])
        self.assertEqual(m.keyword_variants('进口保健食品ODM'),['跨境保健食品ODM','跨境保健食品','进口保健食品ODM','进口保健食品','保健食品ODM','保健食品'])
        self.assertEqual(m.keyword_variants('进口大健康'),['跨境大健康','进口大健康'])
        self.assertEqual(m.keyword_variants('大健康工厂视频'),['跨境大健康工厂','跨境大健康','大健康工厂'])
        self.assertFalse(any('口服液' in w for w in m.keyword_variants('口服液工厂')))
        self.assertEqual(m.keyword_variants('酸菜工厂'),[])
        self.assertEqual(m.keyword_variants('进口跨境保健'),['跨境保健','进口保健'])

if __name__=='__main__':unittest.main()
