import json
import os
import tempfile
import unittest
from pathlib import Path

import reference_library as reflib


class ReferenceLibraryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["MIXCUT_REFLIB_DB"] = str(Path(self.tmp.name) / "lib.sqlite3")

    def tearDown(self):
        os.environ.pop("MIXCUT_REFLIB_DB", None)
        self.tmp.cleanup()

    def add(self, sha, stage, product, topic, use=0, status="ok"):
        db = reflib.connect()
        tags = {"topic": topic, "boss_question": topic, "stage": stage, "product": product,
                "hook": "", "style": "", "in_scope": product in reflib.IN_SCOPE}
        with db:
            db.execute("INSERT INTO entries(sha256,origin,path,root,status,text,tags,tag_policy,use_count,created_at,updated_at)"
                       " VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                       (sha, "download", "x.mp4", "I盘下载原片", status, "口播" * 30, json.dumps(tags, ensure_ascii=False),
                        reflib.TAG_POLICY, use, "t", "t"))
        db.close()

    def test_judge_skips_silence_short_garbage_and_repeats(self):
        self.assertTrue(reflib.judge([]))
        self.assertIn("太少", reflib.judge([{"text": "你好"}]))
        self.assertIn("乱码", reflib.judge([{"text": "abc def ghi jkl mno pqr stu vwx yz abc def ghi jkl mno"}]))
        repeated = [{"text": "啦啦啦啦啦啦啦啦"} for _ in range(10)]
        self.assertTrue(reflib.judge(repeated))
        good = [{"text": "做跨境保健品之前一定要先问清楚工厂的配方能不能进目标国家的仓库"}, {"text": "不然货到了也上不了架"}]
        self.assertEqual(reflib.judge(good), "")

    def test_library_only_transcribes_full_originals(self):
        self.assertTrue(reflib._e_original(Path("shot_01_000.0-004.0.mp4")))
        self.assertTrue(reflib._e_original(Path("abc-shot-cleanup-v2.mp4")))
        self.assertTrue(reflib._e_original(Path("原片窗口.mp4")))
        self.assertEqual(reflib._e_original(Path("7712386024122387775.mp4")), "")

    def test_pick_prefers_stage_scope_and_less_used(self):
        self.add("a", "label", "粉剂", "标签上的每份含量怎么写", use=3)
        self.add("b", "label", "粉剂", "标签上的每份含量怎么写", use=0)
        self.add("c", "bonded", "软糖", "软糖进保税仓", use=0)
        self.add("d", "label", "片剂", "x", status="skipped")
        picked = reflib.pick("label", "每份含量", k=3)
        self.assertEqual([p["sha256"] for p in picked][:2], ["b", "a"])
        self.assertNotIn("d", [p["sha256"] for p in picked])

    def test_copied_phrase_and_opening_clash(self):
        sentence, shared = reflib.copied_phrase(["很多老板以为标签印上去就完事了。"], "很多老板以为标签印上去就完事了，其实不是")
        self.assertGreaterEqual(len(shared), reflib.COPY_RUN)
        _, shared = reflib.copied_phrase(["先问工厂三件事。"], "今天带大家看软胶囊车间")
        self.assertLess(len(shared), reflib.COPY_RUN)
        ratio, item = reflib.opening_clash("做跨境粉剂先看营养表", [{"body": "做跨境粉剂先看营养表的表头。\n后面", "title": "旧"}])
        self.assertGreater(ratio, reflib.OPENING_LIMIT)


if __name__ == "__main__":
    unittest.main()
