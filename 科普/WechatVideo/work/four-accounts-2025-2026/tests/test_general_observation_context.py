import json,sys,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import general_observation as g

class ContextAndHook(unittest.TestCase):
 def test_real_warehouse_source(self):
  rows=json.loads((ROOT/"production-feed/sources.json").read_text(encoding="utf8"))["articles"]
  item=next(x for x in rows if x["article_id"]=="four-9dfd60ca010b35941c84")
  body=Path(item["selected"]["path"]).read_text(encoding="utf8")
  a="菜鸟推出了定制化仓配一体服务"
  b="2026年，菜鸟计划扩大欧洲、北美、亚太等关键市场的仓网覆盖和自动化升级"
  self.assertIn(a,body);self.assertIn(b,body)
  self.assertEqual(g.topic_hook(item["title"],"海外仓",a,b),"海外仓如何配货？")
 def test_generic_hooks_rejected(self):
  for title in ("品牌出海", "亚马逊观察"):
   with self.assertRaises(ValueError):g.topic_hook(title,"品牌","品牌服务商经营业务。","品牌团队管理业务。")
 def test_context_nearest_complete_sentences(self):
  paragraph="前文句子。"*120
  excerpt=g.context_excerpt(paragraph,"前文",40)
  self.assertTrue(excerpt.startswith("[前文有省略]"));self.assertTrue(excerpt.endswith("。"))
  self.assertLessEqual(len(excerpt.replace("[前文有省略]","")),40)
 def test_context_unbreakable_rejected(self):
  with self.assertRaises(ValueError):g.context_excerpt("长"*600,"后文")
if __name__=="__main__":unittest.main()
