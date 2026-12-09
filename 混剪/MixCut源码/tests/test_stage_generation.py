import sys, unittest, os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src/MixCut/Resources/Brand'))
os.environ['MIXCUT_CONTENT_PROMPTS'] = str(Path(__file__).resolve().parents[1]/'src/MixCut/Resources/Prompts')
from stages import STAGES, stage_script, classify_stage, ending_issue, certificate_issue
from v2_generation import validate_plans, company_ending_issue, generate
from compliance import local_check, normalized, stage_policy

class ClassifierModel:
    def __init__(self, stage): self.stage=stage
    def ask(self, prompt, schema, validate):
        value={'stage':self.stage, 'reason':'依据素材的重点'}
        validate(value)
        return value

class StageTests(unittest.TestCase):
    def test_all_stage_scripts_exist(self):
        for stage in STAGES:
            if stage != 'none': self.assertIn('公司话术',stage_script(stage))
    def test_keywords_and_ambiguity(self):
        self.assertEqual(classify_stage({},'准备进入保税仓')[0], 'bonded')
        self.assertEqual(classify_stage({},'看工厂资质和成分',ClassifierModel('ingredient'))[0], 'ingredient')
        self.assertEqual(classify_stage({},'完全不相干的话题',ClassifierModel('none'))[0], 'none')
        with self.assertRaises(ValueError): classify_stage({},'看工厂资质和成分')
    def test_filing_fields_are_not_topics(self):
        from stages import classify_stage
        for source in ('报关员按要求在申报单填好品名、规格和配方，然后等海关放行。', '这一票货申报要上传装箱单和检测报告。'):
            self.assertEqual(classify_stage({},source)[0], 'none')
        class Model:
            def ask(self,prompt,schema,validate):
                self.prompt=prompt
                value={'stage':'content','reason':'检测报告用来核对含量'}
                validate(value)
                return value
        model=Model()
        self.assertEqual(classify_stage({},'检测报告用于核对标签上的含量，再准备报关。',model)[0],'content')
        self.assertEqual(classify_stage({},'报关前了解保税仓对配方成分的入仓政策。',ClassifierModel('bonded'))[0],'bonded')
        self.assertEqual(classify_stage({},'上传装箱单，再核对标签上的宣传语。')[0],'label')

    def test_removed_customs_export_and_legacy_operations(self):
        import json, tempfile
        from unittest.mock import patch
        import studio, v2_batches
        draft={'id':'old','stage':'customs','status':'已驳回','title_lines':['旧','稿'], 'lines':['旧清关正文'], 'angle_type':'时间点','hook_type':'场景代入型','object':'旧资料','estimated_seconds':10}
        old={'id':'old_ref','rev':1,'title':'旧来源','v2':{'stage':'customs','variants':[draft]}}
        allowed_draft={**draft,'id':'new','stage':'bonded','lines':['保税仓的正文'],'title_lines':['入仓','稿']}
        allowed={'id':'allowed','rev':1,'title':'保留来源','v2':{'stage':'bonded','variants':[allowed_draft]}}
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'out.md'
            with patch.object(v2_batches,'load_ref',side_effect=lambda db,key:{'old_ref':old,'allowed':allowed}[key]):
                with self.assertRaises(ValueError): v2_batches.export_scripts(None,['old_ref'],path)
                self.assertFalse(path.exists())
                result=v2_batches.export_scripts(None,['old_ref','allowed'],path)
                self.assertEqual((result['count'],result['ref_count']),(1,1))
                self.assertIn('保税仓的正文',path.read_text(encoding='utf8'))
                self.assertNotIn('旧清关正文',path.read_text(encoding='utf8'))
        with patch.object(studio,'settings',return_value={}), patch.object(studio,'policy_key',return_value='p'), patch.object(studio,'load_ref',return_value=old):
            for action in ('v2-generate','v2-rewrite'):
                with self.subTest(action=action), self.assertRaisesRegex(ValueError,'已停用'):
                    studio.dispatch(None,{'action':action,'id':'old_ref','rev':1,'variant_id':'old'},None)
            self.assertEqual(old['v2']['variants'],[draft])
            with patch.object(studio,'save_with_policy') as saved, patch.object(studio,'state',return_value={}):
                studio.dispatch(None,{'action':'v2-stage','id':'old_ref','rev':1,'stage':'label'},None)
            updated=saved.call_args.args[1]
            self.assertEqual(updated['v2']['stage'],'label')
            self.assertEqual(updated['v2']['variants'],[])
            self.assertEqual(updated['withdrawn_creative'][0]['draft'],draft)
            import v2_generation
            with patch.object(v2_generation,'generate',return_value={'stage':'label','variants':[]}) as generated, patch.object(studio,'save_with_policy'), patch.object(studio,'state',return_value={}):
                studio.dispatch(None,{'action':'v2-generate','id':'old_ref','rev':1,'kind':'spoken','source_text':'标签文字'},None)
            self.assertEqual(generated.call_args.kwargs['stage_override'],'label')


    def test_removed_customs_and_mixed_sources(self):
        from stages import stage_example
        self.assertNotIn('customs', STAGES)
        for text in ('货到港口，怎么报关申报？', '胶囊物流报关，资料由谁上传？', '海关要求上传什么证明才能放行？'):
            self.assertEqual(classify_stage({}, text)[0], 'none')
        for text,expected in [('报关时核对产品标签文字','label'),('物流出货前核对配方成分','ingredient'),('报关前核对产品证书','certificate'),('物流进保税仓前查仓方要求','bonded')]:
            self.assertEqual(classify_stage({},text)[0],expected)
        with self.assertRaises(ValueError): stage_script('customs')
        with self.assertRaises(ValueError): stage_example('customs')

    def test_unconfirmed_paths_or_visuals_not_evidence(self):
        with self.assertRaises(ValueError): classify_stage({'path':'保税仓.mp4','template':{'summary':'标签'}},'')
        with self.assertRaises(ValueError): classify_stage({'verified_screen_facts':{'facts':[{'path':'保税仓.mp4','timestamp':'标签'}]}},'')
    def test_service_checks(self):
        examples={'label':'万物荟生产前审核香港和内地标签', 'ingredient':'万物荟确认成分留存记录，讲清风险再定配方', 'content':'万物荟办理食环署产品检查证书，核实含量', 'certificate':'万物荟协助办理自由销售证', 'bonded':'万物荟法务团队了解保税仓对不同成分的政策，先给入仓建议，再往下做', 'ecommerce':'万物荟深耕电商十多年，熟悉各个平台规则，留存跟踪不同平台销售情况，让你少走弯路'}
        for stage,text in examples.items():
            self.assertEqual(ending_issue(stage,text),'')
            self.assertTrue(ending_issue(stage,'万物荟能帮你'))
        self.assertTrue(company_ending_issue({'lines':['万物荟能帮你'],'stage':'ingredient'},'spoken','',{'enabled':True,'brand':{'name':'万物荟'}}))
    def test_each_critical_service_clause(self):
        samples = {
            'bonded': ('万物荟法务团队了解保税仓对不同成分的政策，先给入仓建议，再往下做', ['不同成分','先给入仓建议']),
            'ecommerce': ('万物荟在电商深耕十多年，熟悉各个平台规则，留存跟踪不同平台销售情况，让你少走弯路', ['电商','十多年','熟悉','规则','留存','跟踪','不同平台','销售情况','少走弯路']),
            'label': ('万物荟生产前审核香港与内地的标签', ['生产前','审核','香港','内地','标签']),
        }
        for stage,(text,required) in samples.items():
            self.assertFalse(ending_issue(stage,text), stage)
            for part in required:
                with self.subTest(stage=stage,part=part):
                    self.assertTrue(ending_issue(stage,text.replace(part,'')))

    def test_bonded_loss_qualification_stays_with_loss_claim(self):
        from stage_quality import body_issues
        for line in ('货进不去，钱就打水漂——这一批可能直接压在仓库。','你做出来的货没地方进，钱白付，库存全亏，还可能被退单。'):
            with self.subTest(line=line):
                self.assertTrue(any('损失' in x for x in body_issues({'lines':[line]}, [], 'bonded')))
        self.assertTrue(any('政策已经变化' in x for x in body_issues({'lines':['这背后不是配方错，是仓的政策变了。']}, [], 'bonded')))
        for line in ('货进不去，这批货可能压在仓库。','资金可能打水漂，老板还得重新找仓。'):
            with self.subTest(line=line):
                self.assertFalse(body_issues({'lines':[line]}, [], 'bonded'))

    def test_examples_reach_all_generation_calls_and_authorized_ending(self):
        from stages import stage_example, BONDED_ALTERNATIVE
        from stage_quality import body_issues
        self.assertIn('先选仓，再定配方', stage_example('bonded'))
        self.assertIn('仅借钩子', stage_example('ecommerce'))
        self.assertFalse(ending_issue('bonded', BONDED_ALTERNATIVE))
        first={'title_lines':['首单','入仓'], 'lines':['首单配方还没有确定，先把目标仓问清楚。', BONDED_ALTERNATIVE]}
        second={'title_lines':['换仓','核对'], 'lines':['换仓补货时先核对新仓接不接收这份配方。', BONDED_ALTERNATIVE]}
        self.assertFalse(body_issues(first,[second],'bonded', ''))
        repeated='这批货需要提前核对配方对应的仓方要求。'
        self.assertTrue(body_issues({'lines':['首单先问仓。',repeated,BONDED_ALTERNATIVE]},[{'lines':['换仓先核对。',repeated,BONDED_ALTERNATIVE]}],'bonded',''))
        class Model:
            def __init__(self): self.phases=[]
            def ask(self, prompt, schema, validate=None):
                fields=schema['properties']
                if 'plans' in fields:
                    self.phases.append('plan'); self.assert_example(prompt)
                    value={'plans':[{'angle_type':'判断顺序','hook_type':'痛点提问型','object':'水飞蓟','opening':'水飞蓟该怎么查','hook_reason':'先问风险','uses_source_hook':'no'}]}
                elif 'title_top' in fields:
                    self.phases.append('length' if prompt.startswith('在事实') else 'draft'); self.assert_example(prompt)
                    value={'title_top':'成分先核对','title_bottom':'水飞蓟怎么查','lines':['水飞蓟该怎么查？','香港万物荟保健食品工厂确认成分留存记录，讲清成分风险，再确定配方。']}
                    if prompt.startswith('在事实'): raise ValueError('模拟长度调整失败')
                else:
                    value={key:({'risk_level':'pass','issues':[]} if 'risk_level' in spec['properties'] else {'issues':[]}) for key,spec in fields.items()}
                if validate: validate(value)
                return value
            def assert_example(self,prompt):
                assert '做跨境保健品定配方，先问工厂两件事。' in prompt
        model=Model();cfg={'enabled':True,'brand':{'name':'香港萬物薈'},'rules':{'categories':[]}}
        generate({'duration':60},cfg,model,'spoken','原片材料',1,stage_override='ingredient')
        self.assertEqual(model.phases,['plan','draft','length'])

    def test_complete_bonded_example_reaches_each_generation_phase(self):
        from stages import stage_example
        example = stage_example('bonded')
        final_line = example.splitlines()[-1]
        self.assertIn('万物荟保健食品工厂', final_line)
        class Model:
            def __init__(self): self.phases=[]
            def ask(self, prompt, schema, validate=None):
                fields=schema['properties']
                if 'plans' in fields:
                    self.phases.append('plan'); value={'plans':[{'angle_type':'判断顺序','hook_type':'痛点提问型','object':'目标仓','opening':'首单先问什么','hook_reason':'先选仓','uses_source_hook':'no'}]}
                elif 'title_top' in fields:
                    self.phases.append('length' if prompt.startswith('在事实') else 'draft')
                    value={'title_top':'目标仓','title_bottom':'先核对','lines':['首单先问什么？','香港万物荟保健食品工厂帮你核对目标仓对配方成分的要求。']}
                else:
                    value={key:({'risk_level':'pass','issues':[]} if 'risk_level' in spec['properties'] else {'issues':[]}) for key,spec in fields.items()}
                if 'plans' in fields or 'title_top' in fields:
                    assert final_line in prompt
                    assert '示范公司收尾略' not in prompt
                if 'title_top' in fields and prompt.startswith('在事实'): raise ValueError('模拟长度调整失败')
                if validate: validate(value)
                return value
        model=Model();cfg={'enabled':True,'brand':{'name':'香港萬物薈'},'rules':{'categories':[]}}
        generate({'duration':60},cfg,model,'spoken','原片材料',1,stage_override='bonded')
        self.assertEqual(model.phases,['plan','draft','length'])

    def test_bonded_natural_service_and_historical_endings(self):
        cases = [
            '我们香港万物荟保健食品工厂有相关的法务团队去了解保税仓对于不同成分的政策。我们会先给你入仓建议，再往下做。',
            '香港万物荟保健食品工厂可以帮你比较两个候选仓对同一份配方成分的要求，给你入仓建议，能否接收由仓方确认。',
            '配方改了，香港万物荟保健食品工厂帮你核对目标仓对新版成分的要求，再由仓方确认。',
            '你把这款胶囊的配方和两份报价上的仓名告诉香港万物荟保健食品工厂。我们的法务团队会了解这两家仓对成分各有什么要求，帮你判断哪家值得接着谈仓租。',
            '把初步配方和想进的仓告诉香港万物荟保健食品工厂。我们的法务团队会了解这个仓对这些成分的要求，先给你入仓建议，再一起定配方。',
            '海外补货要分清现有库存和候选仓；香港万物荟保健食品工厂会结合你的配方给出入仓建议。',
        ]
        for text in cases:
            with self.subTest(text=text): self.assertFalse(ending_issue('bonded',text))
        self.assertTrue(ending_issue('bonded','香港万物荟可以帮你。'))
        from stage_quality import body_issues
        self.assertTrue(body_issues({'lines':['万物荟提供成分合规性建议。']}, [], 'bonded'))

    def test_generate_saves_reviewed_plan_and_override(self):
        class Model:
            def ask(self, prompt, schema, validate=None):
                fields = schema['properties']
                if 'plans' in fields:
                    value={'plans':[{'angle_type':'判断顺序','hook_type':'痛点提问型','object':'水飞蓟','opening':'水飞蓟该怎么查','hook_reason':'先问风险','uses_source_hook':'no'}]}
                elif 'title_top' in fields:
                    value={'title_top':'成分先核对','title_bottom':'水飞蓟怎么查','lines':['水飞蓟该怎么查？定配方之前先问清成分风险。','如果做跨境产品，成分问题等备完原料才发现，原料可能白备。','香港万物荟保健食品工厂每次确定成分都留存记录，讲清成分风险，再确定配方。']}
                elif 'shots' in fields:
                    value={'shots':['工厂车间','原料操作','工作人员记录']}
                else:
                    value={key:({'risk_level':'pass','issues':[]} if 'risk_level' in spec['properties'] else {'issues':[]}) for key,spec in fields.items()}
                if validate: validate(value)
                return value
        cfg={'enabled':True,'brand':{'name':'香港萬物薈'},'rules':{'categories':[]}}
        result=generate({'duration':20},cfg,Model(),'spoken','原片材料',1,stage_override='ingredient')
        self.assertEqual(result['stage'],'ingredient')
        variant=result['variants'][0]
        self.assertEqual(variant['status'],'待审批')
        self.assertEqual(variant['angle_type'],'判断顺序')
        self.assertEqual(variant['review']['level'],'pass')
        self.assertTrue(variant['shot_note'])
        self.assertEqual(len(variant['shots']),len(variant['lines']))
        self.assertEqual(variant['stage'],'ingredient')
        none = generate({'duration':20},cfg,Model(),'spoken','原片材料',1,stage_override='none')
        self.assertEqual(none['stage'],'none')
        self.assertEqual(none['variants'],[])
        self.assertTrue(none['stage_reason'])

    def test_append_plan_schema_excludes_sibling_choices(self):
        class StopPlanning(Exception): pass
        class InspectModel:
            def ask(self, prompt, schema, validate=None):
                fields = schema['properties']['plans']['items']['properties']
                self_fields = {key: fields[key]['enum'] for key in ('angle_type', 'hook_type', 'uses_source_hook')}
                self_fields_expected = {'angle_type': '判断顺序', 'hook_type': '痛点提问型'}
                for field, used in self_fields_expected.items():
                    assert used not in self_fields[field]
                    assert self_fields[field] and all(x in prompt for x in self_fields[field])
                assert self_fields['uses_source_hook'] == ['no']
                with self_case.assertRaises(ValueError):
                    validate({'plans':[{'angle_type':'判断顺序','hook_type':'对比选择型','object':'另一个对象','opening':'另一个不同的开头','hook_reason':'理由','uses_source_hook':'no'}]})
                raise StopPlanning()
        self_case = self
        sibling = {'angle_type':'判断顺序','hook_type':'痛点提问型','object':'首单配方','opening':'首单该怎么做','uses_source_hook':'yes'}
        cfg = {'enabled':True,'brand':{'name':'香港萬物薈'},'rules':{'categories':[]}}
        with self.assertRaises(StopPlanning):
            generate({'duration':20},cfg,InspectModel(),'spoken','原片材料',1,previous={'variants':[sibling]},stage_override='ingredient')

    def test_old_brand_cta_not_sent_to_stage_review_or_audit(self):
        from v2_generation import review_v2, audit_attribution
        cfg={'enabled':True,'brand':{'name':'香港万物荟','call_to_action':['私信领取过时的报价样品口令']},'rules':{'categories':[]}}
        class Model:
            def __init__(self): self.prompts=[]
            def ask(self,prompt,schema,validate=None):
                self.prompts.append(prompt)
                result={}
                for key,spec in schema['properties'].items():
                    result[key]={'risk_level':'pass','issues':[]} if 'risk_level' in spec['properties'] else {'issues':[]}
                if validate: validate(result)
                return result
        model=Model();variant={'id':'v','stage':'label','title_lines':['标签'], 'lines':['香港万物荟生产前审核香港和内地标签。']}
        reviews=review_v2(model,[variant],cfg)
        audit_attribution(model,[variant],'参考素材',cfg,reviews)
        self.assertEqual(len(model.prompts),2)
        self.assertTrue(all('私信领取过时的报价样品口令' not in p for p in model.prompts))
        self.assertEqual(cfg['brand']['call_to_action'],['私信领取过时的报价样品口令'])

    def test_certificate_fact_and_action(self):
        body='生产前按具体订单核对需不需要自由销售证，证明产品可在香港合法销售。香港万物荟可以协助办理。'
        from stages import stage_example
        sample = stage_example('certificate')
        self.assertFalse(certificate_issue(sample,sample,None))
        self.assertFalse(certificate_issue(body,body,'自由销售证'))
        self.assertFalse(certificate_issue(body+'我们不能保证放行。',body+'我们不能保证放行。','自由销售证'))
        self.assertTrue(certificate_issue(body.replace('香港合法销售','内地合法销售'),body.replace('香港合法销售','内地合法销售'),'自由销售证'))
        for altered in (body.replace('合法销售','取得销售许可'),body+'必须由工厂协助申请',body+'三张必要证书',body+'产品检查证书'):
            with self.subTest(altered=altered): self.assertTrue(certificate_issue(altered,altered,'自由销售证'))

    def test_stage_policy_isolated_and_scope_preserved(self):
        cfg={'brand':{'name':'香港萬物薈'},'rules':{'categories':[{'name':'旧','level':'block','words':['第一']}]}}
        derived=stage_policy(cfg)
        self.assertEqual(cfg['rules']['categories'][0]['words'],['第一'])
        self.assertEqual(derived['rules']['categories'][0]['words'],['贴牌'])
        self.assertFalse(local_check('第一次',derived['rules'],derived))
        self.assertTrue(local_check('贴牌',derived['rules'],derived))
        self.assertTrue(local_check('饮料',derived['rules'],derived))

    def test_banned_word(self):
        cfg={'brand':{'name':'万物荟'}}
        self.assertTrue(local_check('贴牌',{'categories':[{'name':'禁用','level':'block','words':['贴牌']}]},cfg))
    def test_plans(self):
        a={'angle_type':'判断顺序','hook_type':'痛点提问型','object':'水飞蓟','opening':'这款成分你查了吗','hook_reason':'提问','uses_source_hook':'yes'}
        b={'angle_type':'二选一','hook_type':'对比选择型','object':'辅酶Q10','opening':'两个项目该怎么选','hook_reason':'对比','uses_source_hook':'no'}
        validate_plans([a,b])
        for patch in ({'angle_type':a['angle_type']},{'hook_type':a['hook_type']},{'object':a['object']},{'uses_source_hook':'yes'},{'opening':a['opening']}):
            with self.subTest(patch=patch), self.assertRaises(ValueError): validate_plans([a,{**b,**patch}])
        validate_plans([a],[b],a)
        with self.assertRaises(ValueError): validate_plans([a],[{**b,'object':a['object']}],a)

if __name__=='__main__': unittest.main()
