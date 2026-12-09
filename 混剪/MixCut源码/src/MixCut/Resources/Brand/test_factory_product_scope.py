from runtime_paths import path as runtime_path
import unittest
from factory_product_scope import eligible, classify_scene, classify_frames, source_context, source_is_only_excluded, excluded_terms, source_allows_cross_shot_context, owned_context, no_observed_motion

class ProductScopeTests(unittest.TestCase):
    def test_reviewed_material_requires_recorded_tags(self):
        pending = {'status':'待分类', 'evidence':{'field':'description'}}
        self.assertTrue(eligible({'file':'混料.mp4', 'reviewed':True, 'legacy_classification':pending}))
        self.assertTrue(eligible({'file':'粉剂.mp4', 'reviewed':True, 'dosage_tags':['粉剂'], 'stage_tags':['包装']}))
        self.assertFalse(eligible({'file':'食品.mp4', 'description':'食品原料混料','reviewed':True}))
        self.assertFalse(eligible({'file':'食品.mp4', 'reviewed':False, 'legacy_classification':pending}))
        self.assertFalse(eligible({'file':'食品.mp4', 'reviewed':True, 'legacy_classification':pending, 'scope_status':'异业'}))

class FrameScopeTests(unittest.TestCase):
    def test_raw_screen_does_not_guess_why_a_frame_was_negative(self):
        self.assertFalse(no_observed_motion(['否'] * 3))
        self.assertTrue(no_observed_motion(['否，只有静止的货架', '否', '否']))
        self.assertFalse(no_observed_motion(['否，底部字幕遮挡机器', '否', '否']))
        self.assertFalse(no_observed_motion(['否，瓶子正在输送', '否', '否']))

    def test_products_and_negation(self):
        self.assertTrue(classify_scene('食品固体饮料粉包封口')['eligible'])
        self.assertTrue(classify_scene('食品冲剂粉包封口')['eligible'])
        self.assertTrue(classify_scene('食品粉剂生产，不是软糖、口服液')['eligible'])
        for text in ('食品咖啡粉生产', '食品奶粉灌装', '食品面团压片生产', '食品面包生产', '食品肉类加工', '食品零食包装', '食品液体饮料灌装'):
            self.assertFalse(classify_scene(text)['eligible'], text)
        self.assertFalse(classify_scene('食品工厂，屏幕显示片剂、粉剂、软胶囊、硬胶囊，设备生产')['eligible'])

    def test_title_trust(self):
        ctx = source_context('片剂源头厂家生产线', 'https://example.com/video/1')
        self.assertEqual(ctx['forms'], ['片剂'])
        self.assertTrue(classify_scene('设备生产运行', factory_context=ctx)['eligible'])
        self.assertIsNone(source_context('软糖与片剂代工厂', 'https://example.com/1'))
        self.assertIsNone(source_context('片剂和粉剂工厂', 'https://example.com/1'))
        self.assertIsNone(source_context('片剂产品', 'https://example.com/1'))
        self.assertTrue(source_is_only_excluded('软糖饮料生产'))
        self.assertFalse(source_is_only_excluded('固体饮料粉剂生产'))

    def test_observed_not_speculation_or_signs(self):
        self.assertFalse(excluded_terms('是，设备封口，不是软糖，是粉包生产'))
        self.assertFalse(excluded_terms('是，设备封口，可能是咖啡粉'))
        self.assertFalse(excluded_terms('是，设备封口，无法确定是否药品'))
        actual = '是，画面中可见食品生产动作，机器正在对产品封口。在机器上方，有一个标牌，上面写着“提供各种剂型的生产”，并列出了硬胶囊、软胶囊、片剂、粉剂、软糖、饮品等剂型。'
        self.assertFalse(excluded_terms(actual))
        self.assertFalse(classify_scene(actual)['eligible'])
        self.assertTrue(excluded_terms('是，机器正在加工咖啡粉'))
        self.assertFalse(excluded_terms('是，大型的制药生产设备，正在筛选白色粉末'))
        self.assertFalse(excluded_terms('是，用于生产各种剂型的制药设备'))
        self.assertTrue(excluded_terms('是，制药车间内生产药品'))
        self.assertFalse(classify_scene('是，大型的制药生产设备筛选白色粉末')['eligible'])
        self.assertTrue(classify_scene('固体饮料粉包封口')['eligible'])
        self.assertTrue(classify_scene('冲剂装袋')['eligible'])
        self.assertTrue(classify_scene('粉包封口')['eligible'])
        self.assertIsNone(source_context('压片生产线', 'https://example.com/1'))
        self.assertIsNone(source_context('粉末工厂', 'https://example.com/1'))
        self.assertIsNone(source_context('宠物保健食品片剂工厂', 'https://example.com/1'))

    def test_mixed_sources_and_pet_food(self):
        self.assertFalse(source_allows_cross_shot_context('片剂软糖饮品代工厂'))
        self.assertTrue(source_allows_cross_shot_context('片剂固体饮料生产线'))
        self.assertTrue(source_allows_cross_shot_context('食品工厂'))
        self.assertFalse(classify_scene('食品工厂宠物食品粉包生产')['eligible'])
        self.assertFalse(classify_scene('食品工厂宠物保健粉剂装袋')['eligible'])
        self.assertFalse(excluded_terms('工厂粉包生产，不是宠物食品'))

    def test_own_source_does_not_require_visible_food_words(self):
        factory = owned_context(str(runtime_path('media_library') / '万物荟工厂/line.mp4'))
        warehouse = owned_context(str(runtime_path('media_library') / '保税仓素材/line.mp4'))
        self.assertTrue(classify_frames(['是，工人持续操作设备进行封口']*3, factory_context=factory)['eligible'])
        self.assertFalse(classify_frames(['是，工人正在加工面包']*3, factory_context=factory)['eligible'])
        result = classify_frames(['是，叉车正在搬运托盘']*3, factory_context=warehouse)
        self.assertTrue(result['eligible'])
        self.assertEqual(result['stage_tags'], ['保税仓'])
        self.assertFalse(classify_frames(['是，叉车正在搬运托盘']*3, factory_context={'owned_kind':'保税仓'})['eligible'])

    def test_two_production_frames_and_veto(self):
        ctx = source_context('片剂生产线工厂', 'https://example.com/1')
        a = ['是，设备生产片剂', '是，工人操作生产设备，可能有灰尘', '否，空镜头']
        r = classify_frames(a, factory_context=ctx)
        self.assertTrue(r['eligible'], r)
        self.assertEqual(r['production_count'], 2)
        self.assertFalse(classify_frames(a[:2] + ['是，面团压片'], factory_context=ctx)['eligible'])
        self.assertFalse(classify_frames(['是，设备生产片剂', '不确定，生产设备', '否，空镜头'], factory_context=ctx)['eligible'])
        self.assertFalse(classify_frames(a[:2], factory_context=ctx)['eligible'])
        self.assertFalse(classify_frames(['是，主播对着镜头讲话，介绍片剂生产线']*3, factory_context=ctx)['eligible'])
        self.assertFalse(classify_frames(a[:2]+['是，机器正在液体灌装'], factory_context=ctx)['eligible'])

if __name__ == '__main__': unittest.main()
