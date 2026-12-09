"""Regression checks against the actual pinned offline SAU archive."""
import ast
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'sidecar'))
from apply_patches import patch_video

class PinnedUploaderTests(unittest.TestCase):
 def test_native_offline_patch_preserves_editor_and_bounds_retry(self):
  archive=ROOT/'sidecar/dist/runtime.zip'
  with zipfile.ZipFile(archive) as z,tempfile.TemporaryDirectory() as temp:
   root=Path(temp)
   for platform,cls,note in [('douyin','DouYinVideo','DouYinNote'),('xiaohongshu','XiaoHongShuVideo','XiaoHongShuNote'),('tencent','TencentVideo',None)]:
    p=root/'uploader'/f'{platform}_uploader'/'main.py';p.parent.mkdir(parents=True)
    p.write_bytes(z.read(f'vendor/social-auto-upload/uploader/{platform}_uploader/main.py'))
    patch_video(root,platform,cls);source=p.read_text(encoding='utf8');compile(source,str(p),'exec')
    if note:
     source=source.split('class '+note+'(')[0]
     self.assertIn('pre_submit_error(error)',source)
     self.assertNotIn('await page.keyboard.press("Escape")',source)
    if platform=='douyin':
     for n in ast.walk(ast.parse(source)):
      if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr in ('evaluate','eval_on_selector'):
       for arg in n.args:
        if isinstance(arg,ast.Constant) and isinstance(arg.value,str):self.assertNotIn('.remove(',arg.value)
if __name__=='__main__':unittest.main()
