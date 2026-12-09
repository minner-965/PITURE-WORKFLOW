import tempfile,unittest
from pathlib import Path
import build_payload as b

class PayloadTests(unittest.TestCase):
 def test_excludes_both_text_model_copies_but_keeps_vl_and_runtime(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d)
   for name in ('local-editor/Qwen3-'+'4B-Instruct-2507-Q4_K_M.gguf','local-editor-vulkan-b6900/Qwen3-'+'4B-Instruct-2507-Q4_K_M.gguf','local-editor/vision/Qwen3VL-2B-Instruct-Q4_K_M.gguf','local-editor/vision/mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf','local-editor/runtime/llama-server.exe'):
    p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b'x')
   names=[dst for _,dst in b.files(root,'payload','02-project')]
   self.assertEqual(3,len(names));self.assertTrue(any('Qwen3VL' in n for n in names));self.assertTrue(any('mmproj' in n for n in names));self.assertTrue(any('llama-server' in n for n in names));self.assertFalse(any('4B-Instruct-2507' in n for n in names))
 def test_no_old_editor_override(self):
  self.assertFalse(any(dst.endswith('production-updates/editor.py') for _,dst in b.sources('07-handoff')))
 def test_smoke_and_setup_do_not_start_or_restore_text_editor(self):
  import ast,inspect,quality_check,setup_workspace
  source=inspect.getsource(quality_check)
  self.assertNotIn('Qwen3-'+'4B-Instruct',source)
  self.assertNotIn('def test_editor',source)
  self.assertNotIn('install_portable_editor',inspect.getsource(setup_workspace))
  tree=ast.parse(source)
  self.assertTrue(any(isinstance(n,ast.Constant) and isinstance(n.value,str) and 'Qwen3VL-2B' in n.value for n in ast.walk(tree)))
if __name__=='__main__':unittest.main()
