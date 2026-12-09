import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import material
material.series_rules['文案'].setdefault('科普新稿',{'版本':'test','跨境用语来源':'.agents/skills/rewrite-wanwuhui-videos/SKILL.md'})
import editor


class FakeWriter:
    metadata={'provider':'fake'}
    def __init__(self, reviews):
        self.reviews=iter(reviews)
        self.prompts=[]
    def ask(self,prompt,contract):
        self.prompts.append(prompt)
        return next(self.reviews)


class ScienceWritingTests(unittest.TestCase):
    def run_plan(self, reviews, account='四号'):
        writer=FakeWriter(reviews)
        scene=lambda evidence,voice: dict(head='原文事实',focus='事实内容',note='核对事实内容',voice=voice,evidence=evidence)
        def complete(role,prompt,fields,seed,budget):
            if 'factory' not in fields:
                return dict(genre='数据解读',title='该看什么',editorialBrief={'audience':'品牌采购商','decision':'核对产品资料','articleSummary':'文章讨论产品资料需要如何核对','originalHook':'问答','originalAngle':'核对产品资料','hook':'问答','reason':'用于核对项目资料'},opening=scene('E01','准备送印时该看什么？'),article=[scene('E02','原料'*15+'。'),scene('E03','标签'*15+'。')],excludedNames=[])
            return dict(factory={'head':'工厂分工','focus':'粉剂','note':'按需求制作粉剂','voice':'跨境粉剂'+'核对'*18+'。','companyFacts':[next(iter(editor.brand_editor.FACTS))]},close=scene('E03','配料'*23+'。'))
        src={'title':'产品资料','text':'原料需要核对。标签需要核对。销售地也需要核对。','publisher':'作者','url':'fixture','preview':False}
        row={'序号':1,'原文':'fixture','日期':'2025-01-01'}
        token=editor._writer.set(writer)
        try:
            with tempfile.TemporaryDirectory() as tmp, patch.object(editor,'complete_fields',side_effect=complete), \
                 patch.object(editor,'grounded'),patch.object(editor,'review_claims'), \
                 patch.object(editor.brand_editor,'guidance',return_value='跨境规则'), \
                 patch.object(editor.brand_editor,'retention_rule',return_value=None), \
                 patch.object(editor.brand_editor,'lead_rule',return_value=None), \
                 patch.object(editor.brand_editor,'WRITING_VERSION','test',create=True), \
                 patch.object(editor.narrative,'choose',return_value=next(iter(editor.narrative.FORMS))), \
                 patch.object(editor.narrative,'prior_forms',return_value=[]), \
                 patch.object(editor.narrative,'reference_for',return_value=None):
                result=editor.write_plan(Path(tmp)/'never-created',row,account,src,'',save=False)
                self.assertFalse((Path(tmp)/'never-created').exists())
                return result,writer
        finally:
            editor._writer.reset(token)

    def test_all_accounts_use_new_brand_structure_and_full_source_review(self):
        for account in ('单篇','跨境白皮书','四号'):
            plan,writer=self.run_plan([{'issues':[]}],account)
            self.assertEqual(plan['writingStandard'],'test')
            self.assertEqual(len(plan['scenes']),5)
            self.assertEqual(plan['scenes'][-1]['voice'],'配料'*23+'。')
            self.assertEqual(plan['spokenPace']['characters'],155)
            self.assertIn('销售地也需要核对',writer.prompts[0])

    def test_semantic_failure_rewrites_once(self):
        _,writer=self.run_plan([{'issues':['首问没有回答']},{'issues':[]}])
        self.assertEqual(len(writer.prompts),2)

    def test_persistent_issue_is_pending(self):
        with self.assertRaisesRegex(ValueError,'待处理.*语义复审未通过'):
            self.run_plan([{'issues':['事实不符']},{'issues':['事实仍不符']}])

    def test_malformed_review_does_not_pass(self):
        with self.assertRaisesRegex(ValueError,'待处理.*语义复审结果无效'):
            self.run_plan([{},{}])

    def test_pace_counts_letters_and_digits_but_not_punctuation(self):
        self.assertEqual(editor.spoken_char_count('辅酶 Q10，2.5%。'),7)

    def test_pace_rejects_outside_word_bounds_and_extra_sentences(self):
        for length in (140,180):
            sizes=[8,33,33,33,length-107]
            scenes=[{'voice':'字'*n+'。'} for n in sizes]
            self.assertEqual(editor.check_spoken_pace(scenes)['characters'],length)
        for length in (139,181):
            scenes=[{'voice':'字'*n+'。'} for n in [8,33,33,33,length-107]]
            with self.assertRaisesRegex(ValueError,'口播有'):
                editor.check_spoken_pace(scenes)
        scenes[4]['voice']='三句。要拦。再追加。'
        with self.assertRaisesRegex(ValueError,'第 5 镜有 3 句'):
            editor.check_spoken_pace(scenes)


if __name__=='__main__':
    unittest.main()
