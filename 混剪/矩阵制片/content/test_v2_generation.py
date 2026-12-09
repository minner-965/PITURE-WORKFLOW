"""Focused v2 regressions; uses no production database or media."""
from runtime_paths import path as runtime_path

import copy

import tempfile

import sqlite3
import unittest

from pathlib import Path

from unittest.mock import patch



import v2_generation as v

import studio
from store import DEFAULTS, dump





class V2Tests(unittest.TestCase):
    def setUp(self):
        temporary_data = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_data.cleanup)
        rotation_data = patch('v2_batches.DATA', Path(temporary_data.name))
        rotation_data.start()
        self.addCleanup(rotation_data.stop)
        self.event_db = sqlite3.connect(':memory:')
        self.event_db.row_factory = sqlite3.Row
        self.event_db.execute('CREATE TABLE settings(id INTEGER PRIMARY KEY, data TEXT NOT NULL)')
        self.event_db.execute('INSERT INTO settings VALUES(1,?)', (dump(DEFAULTS),))
        self.addCleanup(self.event_db.close)


    def test_write_request_uses_complete_current_skill_on_every_run(self):
        import os
        from stages import workspace_root
        root = workspace_root()
        skill = Path('.agents/skills/rewrite-wanwuhui-videos/SKILL.md')
        talk = skill.parent / 'references/环节话术.md'
        examples = Path('万物荟/WWHP/run/文案修订/环节版示范五篇_20261201.md')
        with tempfile.TemporaryDirectory() as work:
            workspace = Path(work)
            for relative in (skill, talk, examples):
                target = workspace / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes((root / relative).read_bytes())
            prompts = []
            class CaptureModel:
                def ask(self, prompt, schema, validate=None):
                    prompts.append(prompt)
                    raise RuntimeError('记录已发给模型的计划提示词')
            config = {'enabled':True, 'brand':{'name':'香港万物荟'}, 'rules':{'categories':[]}}
            with patch.dict(os.environ, {'MIXCUT_MATRIX_WORKSPACE':work}):
                for marker in ('测试副本第一版。', '测试副本第二版。'):
                    source = (root / skill).read_text(encoding='utf-8-sig') + '\n' + marker
                    (workspace / skill).write_text(source, encoding='utf8')
                    with self.assertRaisesRegex(RuntimeError, '计划提示词'):
                        v.generate({'duration':30}, config, CaptureModel(), 'spoken', '准备做硬胶囊，先看销售平台的规则。', stage_override='ecommerce')
                    self.assertTrue(prompts[-1].startswith("【文案技能全文】\n" + source))
                    self.assertIn((root / examples).read_text(encoding='utf-8-sig'), prompts[-1])
                self.assertNotIn('测试副本第一版。', prompts[-1])

    def test_long_chinese_prompt_reaches_writer_without_truncation(self):
        from model import Model
        from unittest.mock import Mock
        prompt = '工厂真实对标口播。' * 2500
        writer=Mock();writer.ask.return_value={'ok':True}
        with patch('writing_model.open_writer',return_value=writer):
            self.assertEqual(Model().ask(prompt,{'required':['ok']}),{'ok':True})
        self.assertEqual(writer.ask.call_args.args[0],prompt)
        writer.close.assert_called_once()

    def test_evidence_branches(self):

        ref = {"audio": True, "cues": [], "template": {"summary":"逐镜校正，原片未检出可确认的口播", "rhythm":"底部固定白底信息栏"}}

        self.assertEqual(v.classify(ref)[0], "fixed")

        ref["template"]["rhythm"] = "字幕逐镜变化，叙述生产步骤"

        self.assertEqual(v.classify(ref)[0], "subtitles")

        ref["template"]["rhythm"] = "字幕不明"

        self.assertEqual(v.classify(ref)[0], "")

        ref = {"cues":[{"text":"讲解"}], "transcript_source":"MixCut Whisper"}

        self.assertEqual(v.classify(ref)[0], "spoken")

        ref["transcript_source"] = "Whisper 疑似识别幻觉"

        self.assertEqual(v.classify(ref)[0], "")

        self.assertEqual(v.classify({"audio":True,"cues":[]})[0], "")



    def test_fixed_cut_timing(self):

        self.assertEqual([round(x, 3) for x in v.fixed_durations({"duration":7.616009,"cuts":[2.533333,3.833333,6.466667]})], [2.533,1.3,2.633,1.149])

        variant = {}; v.estimate(variant,"fixed",7.616009)

        self.assertEqual(variant["estimated_seconds"],7.62)



























    def test_relevant_brand_and_source_quote(self):

        brand={"name":"工厂", "selling_points":["片剂和粉剂", "包装设计"], "proof_points":["澳门零售渠道", "GMP认证"]}

        source="可以做片剂和粉剂吗？\n请核对样品。"

        selected=v.relevant_brand(brand,source)

        self.assertEqual(selected["selling_points"],["片剂和粉剂"])

        self.assertEqual(selected["proof_points"],[])

        self.assertEqual(v.source_opening(source),"可以做片剂和粉剂吗？")



    def test_attribution_audit_blocks_only_reported_claim(self):

        class Model:

            def ask(self,prompt,schema,validate):

                x={"v1":{"issues":[{"line":"3", "reason":"品牌资料没有此服务", "suggestion":"删除"}]}, "v2":{"issues":[]}}

                validate(x); return x

        rows=[{"id":"a","title_lines":["标题","标题"],"lines":["我们提供调研"],"shots":["画面"]},{"id":"b","title_lines":["标题","标题"],"lines":["核对片剂"],"shots":["画面"]}]

        reviews={x["id"]:{"level":"pass","ai":{"risk_level":"pass","issues":[]}} for x in rows}

        v.audit_attribution(Model(),rows,"参考工厂服务",{"brand":{}},reviews)

        self.assertEqual(reviews["a"]["level"],"warn")

        self.assertEqual(reviews["a"]["ai"]["issues"][0]["quote"],"我们提供调研")

        self.assertEqual(reviews["b"]["level"],"pass")



    def test_enumerated_service_warning_needs_attribution_and_absent_evidence(self):

        source="我们工厂可以为您提供市场调研、配方研发、包装设计、生产管理、成品运输等一站式服务。"

        brand={"selling_points":["包装设计与生产管理"],"proof_points":[]}

        row={"title_lines":["标题","标题"],"lines":["我们能帮忙做市场调研和包装设计。", "支持片剂。"]}

        warnings=v.source_service_warnings(source,row,brand)

        self.assertEqual(len(warnings),1)

        self.assertIn("市场调研",warnings[0]["reason"])

        self.assertEqual(v.source_service_warnings(source,{"title_lines":[],"lines":["工厂能否提供市场调研？"]},brand),[])

        self.assertEqual(v.source_service_warnings("采购前要考虑市场调研、包装设计。",row,brand),[])



    def test_compliance_blocks(self):

        from compliance import local_check

        cfg = {"enabled":True,"rules":{"categories":[{"name":"医疗", "level":"block", "words":["修复"]}]},"brand":{}}

        self.assertEqual(local_check("修复",cfg["rules"],cfg)[0]["level"],"block")

        result = {"1":{"level":"pass","local":[],"ai":{}}}

        variant = {"id":"1","title_lines":["标题","标题"],"lines":["FDA认证"],"shots":["画面"]}

        model = type('Writer', (), {'ask': lambda *args: {'1': {'risk_level':'pass','issues':[]}}})()
        self.assertEqual(v.review_v2(model,[variant],cfg)["1"]["level"],"block")



    def test_native_transcription_forces_audio_not_cached_subtitle(self):

        ref = {"id":"r","rev":1,"path":"video.mp4","duration":10,"audio":True,"cues":[{"text":"缓存"}],"transcript_source":"已有字幕","drafts":[]}

        request = {"action":"v2-transcribe","id":"r","rev":1}

        import io, json

        response = json.dumps({"cues":[{"text":"有效的口播文字", "start":0, "end":2}],"cuts":[]}) + "\n"

        with patch.object(studio,"settings",return_value={'rules':{'categories':[]}}), patch.object(studio,"policy_key",return_value="p"), patch.object(studio,"load_ref",return_value=ref), patch.object(studio,"save_ref"), patch.object(studio,"state",return_value={}), patch("benchmarks.suspect_transcript",return_value=""), patch.dict("os.environ",{"MIXCUT_CONTENT_NATIVE_MEDIA":"1"}), patch("sys.stdin",io.StringIO(response)), patch("sys.stdout",new_callable=io.StringIO) as output:

            studio.dispatch(None,request,None)

            self.assertIn('"transcribe":true',output.getvalue().replace(' ',''))

            self.assertEqual(ref["transcript_source"],"MixCut Whisper")



    def test_render_pick_explicit_file(self):

        from v2_video import _pick

        with tempfile.TemporaryDirectory() as d:

            path = Path(d)/"clip.mp4"; path.touch()

            item = {"id":"one", "file":str(path), "start":0, "end":8}

            selected, start = _pick({"file":str(path), "source_start":2}, {"one":item}, set(), 1, None)

            self.assertEqual((selected["id"],start),("one",2))

            with self.assertRaises(ValueError): _pick({"file":str(path), "source_start":9}, {"one":item}, set(), 1, None)



    def test_edit_clears_old_render(self):

        ref = {"id":"r","rev":1,"drafts":[],"duration":10,"v2":{"kind":"spoken","duration":10,"variants":[{"id":"a","last_render":{"file":"old.mp4"}}]}}

        req = {"action":"v2-edit","id":"r","rev":1,"variant":"a","title_lines":["上", "下"],"lines":["正文"],"shots":["车间"]}

        with patch.object(studio,"settings",return_value={'rules':{'categories':[]}}), patch.object(studio,"policy_key",return_value="p"), patch.object(studio,"load_ref",return_value=ref), patch.object(studio,"save_with_policy") as saved, patch.object(studio,"state",return_value={}), patch.object(v,"recent_voice_rate",return_value=None), patch.object(v,"audit_attribution"), patch.object(v,"review_v2",return_value={"a":{"level":"pass"}}):

            studio.dispatch(self.event_db,req,None)

        self.assertNotIn("last_render",saved.call_args.args[1]["v2"]["variants"][0])



    def test_render_conflict_removes_new_file(self):

        import hashlib

        variant={"id":"a","stage":"ingredient","title_lines":["上","下"],"lines":["正文"],"shots":["画面"]}

        variant["review"]={"level":"pass","policy":"p","text_hash":hashlib.sha256(v.review_text(variant).encode()).hexdigest()}

        ref={"id":"r","rev":1,"duration":10,"drafts":[],"v2":{"kind":"spoken","stage":"ingredient","duration":10,"variants":[variant]}}

        with tempfile.TemporaryDirectory() as d:

            out=Path(d)/"new.mp4"; out.touch()

            with patch.object(studio,"settings",return_value={"rules":{"categories":[]}}), patch.object(studio,"policy_key",return_value="p"), patch.object(studio,"load_ref",return_value=ref), patch.object(studio,"save_with_policy",side_effect=ValueError("冲突")), patch("v2_video.render_variant",return_value={"file":str(out),"seconds":2,"sha256":hashlib.sha256(b'').hexdigest()}), patch("render.require_current_voice"), patch("film_qc.check_film",return_value={'passed':True,'sha256':hashlib.sha256(b'').hexdigest()}), patch("stages.ending_issue",return_value=""), patch("v2_batches.policy_key",return_value="p"):

                with self.assertRaisesRegex(ValueError,"冲突"):

                    studio.dispatch(self.event_db,{"action":"v2-render","id":"r","rev":1,"variant":"a"},None)

            self.assertFalse(out.exists())



    def test_render_rejects_current_manual_quality_block(self):

        import hashlib

        variant={'id':'a','stage':'ingredient','title_lines':['上','下'],'lines':['正文'],'shots':['画面']}

        digest=hashlib.sha256(v.review_text(variant).encode()).hexdigest()

        variant['review']={'level':'warn','policy':'p','text_hash':digest}

        variant['quality_review']={'status':'需修改','text_hash':digest}

        ref={'id':'r','rev':1,'duration':10,'drafts':[],'v2':{'kind':'spoken','stage':'ingredient','duration':10,'variants':[variant]}}

        with patch.object(studio,'settings',return_value={'rules':{'categories':[]}}), patch.object(studio,'policy_key',return_value='p'), patch.object(studio,'load_ref',return_value=ref), patch('stages.ending_issue',return_value=''), patch('v2_batches.policy_key',return_value='p'):

            with self.assertRaisesRegex(ValueError,'独立核查'):

                studio.dispatch(self.event_db,{'action':'v2-render','id':'r','rev':1,'variant':'a'},None)



    def test_estimate_calibration(self):

        variant={"lines":["一二三四五六"]}; v.estimate(variant,"spoken",10,3)

        self.assertEqual(variant["estimated_seconds"],2)

        self.assertIn("同音色",variant["estimate_basis"])





if __name__ == "__main__": unittest.main()



class CanonicalSourceTests(unittest.TestCase):
    def test_live_workspace_sources_are_reloaded(self):
        import os, shutil, tempfile
        from pathlib import Path
        from unittest.mock import patch
        import stages
        real=Path(str(runtime_path('workspace')))
        files=['.agents/skills/rewrite-wanwuhui-videos/references/环节话术.md','万物荟/WWHP/run/文案修订/环节版示范五篇_20261201.md']
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {'MIXCUT_MATRIX_WORKSPACE':folder}):
            for name in files:
                dst=Path(folder)/name;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(real/name,dst)
            path=Path(folder)/files[0];before=stages.stage_script('label');path.write_text(path.read_text('utf8').replace('跨境标签违规','跨境标签违规现场更新',1),encoding='utf8')
            self.assertIn('现场更新',stages.stage_script('label'));self.assertNotEqual(before,stages.stage_script('label'))
            self.assertIn('标签',stages.stage_example('label'))
            path.unlink()
            with self.assertRaises(FileNotFoundError):stages.stage_script('label')
