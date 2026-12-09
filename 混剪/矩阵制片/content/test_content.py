"""Regression tests for reference isolation, source analysis, and common checks."""

from collections import Counter
from contextlib import ExitStack
from itertools import combinations, product
import io
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
import benchmarks
import benchmark_template as contract
import downloads
import matching
import model
import render
import compliance as scripts
import store
import studio


class FixtureModel:
    def ask(self, prompt, schema, validate=None):
        def value(s):
            if "enum" in s:
                return s["enum"][0]
            if s["type"] == "object":
                return {k: value(v) for k, v in s["properties"].items()}
            if s["type"] == "array":
                return ["工厂看样"] if s["items"] == model.STRING else []
            return "工厂样品如何核对"

        answer = value(schema)
        if validate:
            validate(answer)
        return answer


class ContentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        for mod in (store, benchmarks, downloads, matching, model, render, studio):
            if hasattr(mod, "DATA"):
                self.stack.enter_context(patch.object(mod, "DATA", self.home))
        self.stack.enter_context(patch.object(store, "RULE_FILE", self.home / "rules.json"))
        self.index = self.home / "index.json"
        self.stack.enter_context(
            patch.dict(
                os.environ,
                {
                    "MIXCUT_CONTENT_INDEX": str(self.index),
                    "MIXCUT_CONTENT_NATIVE_DB": str(self.home / "native.sqlite3"),
                },
            )
        )
        self.db = store.connect()
        self.addCleanup(self.db.close)
        self.cfg = store.settings(self.db)
        self.cfg["enabled"] = True
        self.cfg["brand"]["name"] = "其他品牌"
        self.cfg = store.save_settings(self.db, self.cfg)
        self.ai = FixtureModel()

    def ref(self):
        testfile = self.home / "sample.mp4"
        benchmarks.media(
            "ffmpeg",
            [
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=c=blue:s=64x96:r=10:d=1",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=400:duration=1",
                "-shortest",
                "-y",
                testfile,
            ],
        )
        return benchmarks.import_video(self.db, testfile)[0]


    def test_local_samples_and_source_offsets(self):
        cases = {
            "核对交期": "pass",
            "样品规格": "pass",
            "打样沟通": "pass",
            "工厂参观": "pass",
            "私信获取报价": "pass",
            "调理": "warn",
            "可以改善": "warn",
            "排毒": "warn",
            "增强免疫": "warn",
            "第一": "block",
            "行业顶级": "block",
            "可治疗": "block",
            "治愈": "block",
            "保证有效": "block",
            "无效退款": "block",
            "无副作用": "block",
            "可降血压": "block",
            "抗癌": "block",
            "国家级": "block",
            "１００％": "block",
            "最": "block",
        }
        for body, level in cases.items():
            with self.subTest(body=body):
                hits = scripts.local_check("请核对" + body, self.cfg["rules"])
                self.assertEqual(max(["pass"] + [h["level"] for h in hits], key=scripts.LEVELS.index), level)
                for h in hits:
                    self.assertTrue(("请核对" + body)[h["position"] :].startswith(h["quote"]))

    def test_benchmark_schema_and_edited_times(self):
        import copy
        ref = self.ref()
        duration = ref["duration"]
        ref["cues"] = [dict(start=0, end=duration, text="甲乙丙丁戊己庚辛壬癸")]
        draft = dict(name="问答", summary="逐项说明", hook_end=.2, ending_start=.8,
                     hook="提问、悬念 · 以问题引入", ending="邀请合作 · 引导下一步", rhythm="行内字幕",
                     has_presenter=True, units=[dict(purpose="说明", visual="工艺", pattern="举例", weight=1),
                                                dict(purpose="核对", visual="细节", pattern="并列", weight=2)])
        t = benchmarks.timeline(ref,draft)
        self.assertEqual("".join(t["original"]), ref["cues"][0]["text"])
        value = contract.from_editor(t,duration,.5)
        self.assertEqual(value["middle"][-1]["end"],value["ending"]["start"])
        self.assertEqual(value["hook"]["techniques"],["提问","悬念"])
        for mutate in (lambda v: v["middle"][0].update(start=.1), lambda v: v["rhythm"].update(has_presenter="有"),
                       lambda v: v["hook"].update(techniques=["乱写"]), lambda v: v["ending"].update(end=9)):
            bad = copy.deepcopy(value)
            mutate(bad)
            with self.assertRaises(ValueError): contract.validate(bad,duration)

    def test_legacy_template_projection_preserves_editor_and_downstream(self):
        ref = self.ref()
        ref.update(cues=[dict(start=0, end=1, text="甲乙")], cuts=[.5], status="已校正模板",
                   template=dict(name="旧模板", summary="摘要", hook_end=.2, ending_start=.8,
                                 hook="提问 · 询问", ending="咨询 · 联系", rhythm="待核实",
                                 units=[dict(purpose="说明", visual="产品", pattern="讲解", weight=1)]),
                   drafts=[{"id": "H1", "status": "已审批"}], batch={"id": "batch"})
        store.save_ref(self.db, ref)
        before = store.load_ref(self.db, ref["id"])
        projected = studio.state(self.db, ref["id"])["ref"]
        contract.validate(projected["structure"], 1)
        after = store.load_ref(self.db, ref["id"])
        for key in ("template", "drafts", "batch", "status"):
            self.assertEqual(before[key], after[key])
        self.assertEqual(after["rev"], before["rev"] + 1)
        self.assertEqual(studio.state(self.db, ref["id"])["ref"]["rev"], after["rev"])
        broken = self.ref()
        broken["template"] = {"name": "不完整"}
        broken.pop("structure", None)
        store.save_ref(self.db, broken)
        view = studio.state(self.db, broken["id"])["ref"]
        self.assertIn("重新提取", view["status"])
        self.assertEqual(store.load_ref(self.db, broken["id"])["template"], {"name": "不完整"})

    def test_suspect_transcript_is_quarantined_and_empty_evidence_is_provisional(self):
        bad = [dict(start=i, end=i+1, text="字幕志愿者 杨茜茜") for i in range(5)]
        self.assertTrue(benchmarks.suspect_transcript(bad))
        self.assertTrue(benchmarks.suspect_transcript([dict(text="请不吝点赞 订阅 转发 打赏支持明镜与点点栏目")]))
        self.assertFalse(benchmarks.suspect_transcript([dict(text="工厂生产能力满足需求")]))
        ref = {"title": "工厂样片", "duration": 9.0}
        draft = benchmarks.limited_structure(ref, [{}, {}, {}])
        contract.validate(draft, 9.0)
        self.assertIn("证据有限", draft["ending"]["cta_type"])
        self.assertIn("均分草稿", draft["summary"])
        self.assertIn("工厂样片", draft["name"])

    def test_local_frame_captions_are_used_as_evidence(self):
        class CaptionModel:
            bridge = False
            can_caption = True
            def caption_shots(self, ref, shots):
                return ["a machine" for _ in shots]
            def ask(self, prompt, schema, validate, frames=None):
                self.prompt = prompt
                value = {key: {"type": "过渡"} for key in schema["required"]}
                validate(value)
                return value
        model = CaptionModel()
        shots, source = benchmarks.shot_evidence({"duration": 4, "title": "样片", "id": "a", "path": "x"}, [], [2], model)
        self.assertEqual(source, "本机关键帧描述")
        self.assertEqual([s["visual"] for s in shots], ["a machine", "a machine"])
        self.assertIn("a machine", model.prompt)

    def test_repair_zero_length_ending_uses_real_boundaries(self):
        value = dict(name="样片", total_duration=40,
                     hook=dict(start=0, end=5, techniques=["提问"], pattern="问题"),
                     middle=[dict(start=5, end=40, purpose="说明", visual_type="车间", pattern="举例")],
                     ending=dict(start=40, end=40, cta_type="咨询", pattern="联系"),
                     rhythm=dict(avg_shot_seconds=10, subtitle_style="待核实", has_presenter=False), summary="摘要")
        class Select:
            def ask(self, prompt, schema):
                return {"choice": schema["properties"]["choice"]["enum"][0]}
        shots = [dict(start=0,end=10,text="甲"),dict(start=10,end=30,text="乙"),dict(start=30,end=40,text="丙")]
        repair = benchmarks.repair_timing(value, 40, shots, [], Select())
        contract.validate(value, 40)
        self.assertEqual((value["hook"]["end"], value["ending"]["start"]), (5, 30))
        self.assertTrue(value["ending"]["pattern"].startswith("联系"))
        self.assertIn("镜头", repair["method"])
        value["hook"]["techniques"] = ["无效"]
        with self.assertRaises(ValueError): benchmarks.repair_timing(value, 40, shots, [], Select())

    def test_repair_preserves_eight_shot_semantics_and_fractional_end(self):
        for duration in (40.0, 25.912993):
            cuts = [duration * i / 8 for i in range(9)]
            value = dict(name="片", total_duration=duration,
                hook=dict(start=0, end=cuts[1], techniques=["提问"], pattern="开场"),
                middle=[dict(start=cuts[i], end=cuts[i+1], purpose="说明", visual_type="画面", pattern=f"镜头{i}") for i in range(1,8)],
                ending=dict(start=duration, end=duration, cta_type="待核实", pattern="结尾"),
                rhythm=dict(avg_shot_seconds=duration/8, subtitle_style="待核实", has_presenter=False), summary="摘要")
            shots = [dict(start=cuts[i], end=cuts[i+1], text="") for i in range(8)]
            benchmarks.repair_timing(value,duration,shots,[],None)
            contract.validate(value,duration)
            self.assertEqual(value["hook"]["end"], cuts[1])
            self.assertEqual([(u["start"], u["end"]) for u in value["middle"]], list(zip(cuts[1:7], cuts[2:8])))
            self.assertEqual(value["ending"]["start"], cuts[7])
            self.assertIn("镜头7",value["ending"]["pattern"])
            value["middle"][1]["start"] += .2
            value["ending"]["start"] = duration
            with self.assertRaisesRegex(ValueError, "人工核对"):
                benchmarks.repair_timing(value,duration,shots,[],None)

    def test_model_duplicate_techniques_normalized_without_relaxing_schema(self):
        value = benchmarks.limited_structure({"title": "样片", "duration": 9}, [{}])
        value["hook"]["techniques"] = ["提问", "悬念", "提问"]
        benchmarks.normalize_model_techniques(value)
        self.assertEqual(value["hook"]["techniques"], ["提问", "悬念"])
        contract.validate(value, 9)
        for invalid in (["提问", "虚构", "提问"], ["提问", 2], "提问"):
            value["hook"]["techniques"] = invalid
            benchmarks.normalize_model_techniques(value)
            with self.assertRaises(ValueError): contract.validate(value, 9)

    def test_explicit_subtitle_remains_trusted_on_reextract(self):
        ref = self.ref()
        ref.update(transcript_source="导入字幕", cues=[dict(start=0, end=1, text="字幕志愿者 杨茜茜")])
        cues, _, source = benchmarks.cues_for(ref)
        self.assertEqual(source, "导入字幕")
        self.assertTrue(benchmarks.suspect_transcript(cues))

    def test_import_analysis_failure_is_retryable_and_preserves_approved_data(self):
        ref = self.ref()
        args = dict(action="import", paths=[ref["path"]])
        with patch.object(studio,"extract",side_effect=ValueError("模型暂不可用")):
            result = studio.dispatch(self.db,args,self.ai)
        self.assertEqual("分析待重试",result["ref"]["status"])
        self.assertIn("模型暂不可用",result["results"][0]["reason"])
        def done(db,r,model):
            r.update(template={"name":"人员校正"},status="已校正模板",drafts=[{"id":"H1"}])
            return store.save_ref(db,r)
        with patch.object(studio,"extract",side_effect=done) as retry:
            studio.dispatch(self.db,args,self.ai)
            studio.dispatch(self.db,args,self.ai)
            self.assertEqual(retry.call_count,1)
        self.assertEqual(len(store.load_ref(self.db,ref["id"])["drafts"]),1)

    def test_stricter_ai_result(self):
        class Warn:
            def ask(self, prompt, schema, validate):
                res = {
                    "x": {
                        "risk_level": "warn",
                        "issues": [{"quote": "样品", "reason": "表述含糊", "suggestion": "列明规格"}],
                    }
                }
                validate(res)
                return res

        self.assertEqual(scripts.review_many(Warn(), {"x": "样品"}, self.cfg)["x"]["level"], "warn")
        self.assertEqual(scripts.review_many(Warn(), {"x": "最好的样品"}, self.cfg)["x"]["level"], "block")





    def test_policy_changes_block_stale_save(self):
        ref = self.ref()
        key = store.policy_key(store.settings(self.db))
        changed = store.settings(self.db)
        changed["brand"]["name"] = "新品牌"
        store.save_settings(self.db, changed)
        with self.assertRaisesRegex(ValueError, "更新"):
            studio.save_with_policy(self.db, ref, key)

    def test_same_hash_never_in_own_pool(self):
        ref = self.ref()
        copy = self.home / "copied.mp4"
        shutil.copyfile(ref["path"], copy)
        self.index.write_text(
            json.dumps(
                {"media": [{"kind": "video", "relative": "开头/样品.mp4", "path": str(copy), "duration": 1}]}
            ),
            "utf-8",
        )
        self.assertFalse(matching.catalog(self.db, self.cfg))
        _, added = benchmarks.import_video(self.db, copy)
        self.assertFalse(added)
        self.assertEqual(self.db.execute("select count(*) from refs").fetchone()[0], 1)


    def test_fill_gap_with_owned_footage_then_exclude_reference(self):
        ref = self.ref()
        self.db.execute("DELETE FROM refs")
        self.db.commit()
        path = self.home / "own.mp4"
        shutil.copyfile(ref["path"], path)
        result = matching.import_owned(self.db, [path], "细节", "样品包装", self.cfg)
        self.assertEqual(result[0]["status"], "成功")
        self.assertIn("细节", next(iter(matching.catalog(self.db, self.cfg).values()))["groups"])
        benchmarks.import_video(self.db, path)
        self.assertFalse(matching.catalog(self.db, self.cfg))
        self.assertEqual(matching.import_owned(self.db, [path], "开头", "", self.cfg)[0]["status"], "失败")


    def test_image_note_is_skipped_and_login_is_reported(self):
        item = "68233086000000002001f270"
        url = "https://www.rednote.com/discovery/item/" + item
        vendor = self.home / "vendor"
        python = vendor / "XHS-Downloader/env/Scripts/python.exe"
        python.parent.mkdir(parents=True)
        python.touch()
        access = {"url": url, "cookies": [], "note": {"noteId": item, "type": "normal", "imageList": [{}] * 4}}
        with patch.object(downloads, "VENDOR", vendor), patch.object(downloads, "browser_tool", return_value=access) as page:
            row = downloads.fetch(self.db, url, self.cfg)[0]
            self.assertEqual((row["status"], row["item_id"], row["image_count"]), ("跳过", item, 4))
            self.assertEqual(self.db.execute("SELECT count(*) FROM links").fetchone()[0], 0)
            page.return_value = {"login_required": True}
            self.assertIn("小红书下载专用账号登录", downloads.fetch(self.db, url, self.cfg)[0]["reason"])

    def test_douyin_browser_fallback_requires_matching_work(self):
        vendor = self.home / "vendor"
        python = vendor / "TikTokDownloader/env/Scripts/python.exe"
        python.parent.mkdir(parents=True)
        python.touch()
        item = "123456789"
        url = "https://www.douyin.com/video/" + item
        note = {"aweme_id": item, "desc": "工厂探访", "video": {"play_addr": {"url_list": ["media"]}}}
        response = downloads.subprocess.CompletedProcess([], 0, b'{"code":"no_detail","error":"unavailable"}')
        with (
            patch.object(downloads, "VENDOR", vendor),
            patch.object(downloads, "profile", return_value=""),
            patch.object(downloads.subprocess, "run", return_value=response),
            patch("fixed_douyin.call", return_value=note) as page,
        ):
            self.assertEqual(downloads.upstream("抖音", url, item)["media"], ["media"])
            page.return_value = dict(note, aweme_id="987654321")
            with self.assertRaisesRegex(ValueError, "这条视频"):
                downloads.upstream("抖音", url, item)

    def test_media_ranges_are_complete_and_contiguous(self):
        def part(content, header):
            response = io.BytesIO(content)
            response.status = 206
            response.headers = {"Content-Range": header}
            return response

        file = self.home / "media.mp4"
        site = "https://www.rednote.com/"
        with patch.object(downloads.urllib.request, "urlopen", side_effect=[
            part(b"abc", "bytes 0-2/5"), part(b"de", "bytes 3-4/5"),
        ]) as request:
            downloads.copy_media("https://media.example/clip", file, site)
            self.assertEqual(file.read_bytes(), b"abcde")
            self.assertEqual([call.args[0].get_header("Range") for call in request.call_args_list],
                             ["bytes=0-", "bytes=3-"])
        with patch.object(downloads.urllib.request, "urlopen", return_value=part(b"a", "bytes 0-2/3")):
            with self.assertRaisesRegex(ValueError, "不完整"):
                downloads.copy_media("https://media.example/clip", file, site)

    def test_share_text_download_dedup_failure_no_daily_quota(self):
        original = Path(self.ref()["path"])
        self.db.execute("delete from refs")
        self.db.commit()
        text = "分享  https://www.douyin.com/video/123456789 ，复制打开！ 小红书 https://www.xiaohongshu.com/explore/6677aaaabbbbccccdddd"
        self.assertEqual(len(downloads.urls(text)), 2)
        self.assertEqual(downloads.urls(text.replace("https:", r"https\:")), downloads.urls(text))
        self.assertIsNone(downloads.platform("https://douyin.com.example.com/video/1"))

        def extract(service, url, key):
            return {
                "item_id": key,
                "title": "测试作品",
                "author": "作者",
                "likes": 4,
                "comments": 2,
                "favorites": 1,
                "shares": 1,
                "published_at": None,
                "media": ["fixture"],
            }

        captured = []
        with (
            patch.object(downloads, "upstream", side_effect=extract),
            patch.object(downloads, "save_media", side_effect=lambda u, d, r: shutil.copyfile(original, d)),
            patch.object(downloads.time, "sleep"),
        ):
            rows = downloads.fetch(self.db, text + "\n" + downloads.urls(text)[0], self.cfg, captured.append)
            self.assertEqual([r["status"] for r in rows], ["成功", "跳过", "跳过"])
            self.assertEqual(len(captured), 1)
            meta = json.loads(next((self.home / "benchmark_inbox").glob("*.json")).read_text("utf-8"))
            self.assertTrue(
                set(
                    (
                        "platform",
                        "source_url",
                        "item_id",
                        "title",
                        "author",
                        "likes",
                        "comments",
                        "favorites",
                        "shares",
                        "published_at",
                        "fetched_at",
                    )
                )
                <= set(meta)
            )
            rows = downloads.fetch(self.db, "\n".join(f"https://www.douyin.com/video/{700000000+i}" for i in range(51)), dict(self.cfg, quota=2))
            self.assertEqual(len(rows), 51)
            self.assertTrue(all(row["status"] in ("成功", "跳过") for row in rows))
            self.assertEqual(
                downloads.fetch(self.db, "https://example.com/video", self.cfg)[0]["status"], "失败"
            )







class StageFiveGuardTests(unittest.TestCase):




    def test_unverified_service_and_division_promises(self):
        cfg = {"brand": {"name": "万物荟", "selling_points": ["打样", "生产包装及出货"], "proof_points": []}}
        rules = {"categories": []}
        for text in ("可直接量产。", "我们会同步测试其密封性和保质期。", "所有变更需书面确认。",
                     "由客户签字。", "我们会在每个关键节点发送进度单。", "关键节点实时同步。"):
            hits = [h for h in scripts.local_check(text, rules, cfg) if h["category"] == "服务或分工承诺待核实"]
            self.assertTrue(hits, text)
            self.assertIn(hits[0]["quote"], text)
        for text in ("能否直接量产？", "请问谁负责测试密封性？", "建议核对项目分工。", "我们提供打样服务。"):
            self.assertFalse([h for h in scripts.local_check(text, rules, cfg) if h["category"] == "服务或分工承诺待核实"], text)
        cfg["brand"]["proof_points"] = ["我们会同步测试其密封性和保质期"]
        self.assertFalse([h for h in scripts.local_check("我们会同步测试其密封性和保质期。", rules, cfg) if h["category"] == "服务或分工承诺待核实"])

    def test_brand_unverified_process_claims(self):
        cfg = {"brand": {"name": "万物荟", "selling_points": [], "proof_points": []}}
        rules = {"categories": []}
        text = "A厂每小时产能约1200片，B厂约900片，温度25±1℃。标签材质为食品级不干胶，可耐高温。"
        quotes = [h["quote"] for h in scripts.local_check(text, rules, cfg) if h["level"] == "warn"]
        for part in ("1200片", "900片", "25±1℃", "食品级不干胶", "可耐高温"):
            self.assertTrue(any(part in q for q in quotes), part)
        for question in ("请问每小时产能是多少？", "请提供温度25℃的资料。", "这个标签是否耐高温？", "比较两种包装材料。"):
            self.assertFalse(scripts.local_check(question, rules, cfg), question)
        cfg["brand"]["proof_points"] = ["每小时产能约1200片", "25±1℃", "食品级不干胶", "可耐高温"]
        self.assertFalse(scripts.local_check("每小时产能约1200片，25±1℃，食品级不干胶，可耐高温。", rules, cfg))
        self.assertFalse(scripts.local_check(text, rules, {"brand": {"name": "其他品牌"}}))


    def test_certificate_sample_scope(self):
        cfg = {"brand": {"name": "万物荟"}}
        rules = {"categories": []}
        for text in ("要确认配方已通过本地食环署批文验证", "应先核对配方与批文是否匹配再看样"):
            hits = scripts.local_check(text, rules, cfg)
            self.assertEqual(hits[0]["level"], "block")
            self.assertIn(hits[0]["quote"], text)
            self.assertTrue(hits[0]["reason"])
        self.assertFalse(scripts.local_check("请核对证书上的货物、批次和附件。", rules, cfg))
        self.assertFalse(scripts.local_check("核对配方和标签是否一致。", rules, cfg))
        self.assertFalse(scripts.local_check("请客户审核配方说明。", rules, cfg))
        self.assertTrue(scripts.local_check("每一批都有食环署证书。", rules, cfg))
        for body in ("附录覆盖全部原料。", "实物样本包括所有包装。", "所有文件必须由采购方自行核对。", "工厂仅提供原始文件复印件。"):
            self.assertIn("warn", [h["level"] for h in scripts.local_check(body, rules, cfg)])





if __name__ == "__main__":
    unittest.main()
