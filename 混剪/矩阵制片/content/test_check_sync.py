import json, shutil, tempfile, unittest, types
from pathlib import Path
from unittest.mock import patch
import check_sync, sync_rules

class SyncTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);src=sync_rules.ROOT
  files=['.agents/skills/rewrite-wanwuhui-videos/SKILL.md','.agents/skills/rewrite-wanwuhui-videos/references/环节话术.md','万物荟/WWHP/.agents/skills/rewrite-wanwuhui-videos/SKILL.md','万物荟/WWHP/.agents/skills/rewrite-wanwuhui-videos/references/环节话术.md','万物荟/WWHP/run/文案修订/环节版示范五篇_20261201.md','万物荟/WWHP/run/文案修订/入保税仓三篇_20261201.md','WHFactory/project/work/mixcut-windows-main/src/MixCut/MixCut.csproj','矩阵制片/content/sync_features.json','矩阵制片/content/v2_batches.py','矩阵制片/content/v2_video.py','矩阵制片/content/studio.py']
  for rel in files:
   dst=self.root/rel;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(src/rel,dst)
  registry=self.root/'矩阵制片/content/sync_features.json';d=json.loads(registry.read_text(encoding='utf-8'));d['registered_modules']=['v2_video.py','v2_batches.py','studio.py'];d['registered_assets']=[];d['registered_cli']=[];d['registered_sidecar']=[];d['registered_configs']=[];registry.write_text(json.dumps(d,ensure_ascii=False),encoding='utf-8')
  self.assertEqual(sync_rules.run(self.root,True),[])
  for rel in ('矩阵制片/content','WHFactory/project/work/mixcut-windows-main/src/MixCut/Resources/Prompts'):
   target='Brand' if rel.endswith('content') else 'Prompts';dst=self.root/'矩阵制片/程序/MixCut/Resources'/target;dst.mkdir(parents=True,exist_ok=True)
   for p in (self.root/rel).iterdir():
    if p.is_file():shutil.copyfile(p,dst/p.name)
  src_brand=self.root/'WHFactory/project/work/mixcut-windows-main/src/MixCut/Resources/Brand';src_brand.mkdir(parents=True,exist_ok=True)
  for p in (self.root/'矩阵制片/content').iterdir():
   if p.is_file():shutil.copyfile(p,src_brand/p.name)
  build=self.root/'WHFactory/project/work/mixcut-windows-main/src/MixCut/bin/Release/net8.0-windows';build.mkdir(parents=True,exist_ok=True)
  install=self.root/'矩阵制片/程序/MixCut'
  for name in ('MixCut.exe','MixCut.dll'):
   (build/name).write_bytes(b'fixture');(install/name).write_bytes(b'fixture')
 def tearDown(self):self.tmp.cleanup()
 def issues(self,name):return [x for x in check_sync.audit(self.root)['issues'] if x['check']==name]
 def test_baseline_and_drift(self):
  self.assertEqual([x for x in check_sync.audit(self.root)['issues'] if x['severity']=='error'],[])
  p=self.root/'矩阵制片/content/v2_video.py';p.write_text(p.read_text(encoding='utf-8')+'\n# 9524645c\n',encoding='utf-8')
  self.assertTrue(self.issues('old_voice'));self.assertTrue(self.issues('installed_resources'))
 def test_retired_text_model_checks_live_source_and_weights(self):
  kit=self.root/'WechatVideo/_kit';kit.mkdir(parents=True)
  route=kit/'setup_workspace.py';route.write_text('name = "Qwen3-4B-Instruct-2507"',encoding='utf8')
  home=self.root/'WechatVideo/work/revision-tools/local-editor';vision=home/'vision';vision.mkdir(parents=True)
  old=home/'Qwen3-4B-Instruct-2507-Q4_K_M.gguf';old.write_bytes(b'old')
  (vision/'Qwen3VL-2B-Instruct-Q4_K_M.gguf').write_bytes(b'vision')
  self.assertEqual({x['path'] for x in self.issues('retired_text_model')},{str(route),str(old)})
  route.unlink();old.unlink()
  self.assertEqual(self.issues('retired_text_model'),[])
 def test_all_retired_voices_and_live_docs(self):
  p=self.root/'WHFactory/project/AGENTS.md';p.parent.mkdir(parents=True,exist_ok=True)
  for old in check_sync.OLD_IDS:
   p.write_text('旧身份 '+old+'12345678',encoding='utf8')
   self.assertTrue(any(str(p)==x['path'] for x in self.issues('old_voice')),old)
  p.write_text('当前登记',encoding='utf8')
  self.assertFalse(self.issues('old_voice'))
 def test_active_font_voice_and_publication_drift_are_errors(self):
  video=self.root/'矩阵制片/content/v2_video.py'
  video.write_text(video.read_text(encoding='utf8')+"\nlayout['title_px'] = 62\n",encoding='utf8')
  self.assertTrue(any(x['severity']=='error' for x in self.issues('hardcoded_layout')))
  studio=self.root/'矩阵制片/content/studio.py'
  studio.write_text(studio.read_text(encoding='utf8')+"\nvoice = '49461514'\n",encoding='utf8')
  self.assertTrue(any(x['severity']=='error' for x in self.issues('old_voice')))
  service=self.root/'WHFactory/project/work/mixcut-windows-main/src/MixCut/Services/Publishing/PublishingDb.cs'
  service.parent.mkdir(parents=True,exist_ok=True);service.write_text('var limit = Stage == "new" ? 2 : 3;',encoding='utf8')
  self.assertTrue(any(x['severity']=='error' for x in self.issues('publishing_limits')))
 def test_historical_notes_do_not_trigger_active_code_scan(self):
  path=self.root/'WHFactory/project/work/mixcut-windows-main/docs/进度.md';path.parent.mkdir(parents=True,exist_ok=True)
  path.write_text('9524645c 白号每天 2 条',encoding='utf8')
  self.assertFalse(self.issues('old_voice'));self.assertFalse(self.issues('publishing_limits'))
 def test_cli_bridge_sidecar_and_build_drift(self):
  r=self.root;project=r/'WHFactory/project/work/mixcut-windows-main';harness=project/'agent-harness/cli_anything/mixcut';harness.mkdir(parents=True)
  cli=harness/'mixcut_cli.py';cli.write_text("BRIDGE='cli-bridge-v20'",encoding='utf8')
  installed_cli=r/'isolated-cli';installed_cli.mkdir();shutil.copyfile(cli,installed_cli/cli.name)
  bridge_build=project/'src/MixCut.CliBridge/bin/Release/net8.0-windows';bridge_build.mkdir(parents=True)
  bridge_install=r/'矩阵制片/程序/MixCut/cli-bridge-v20';bridge_install.mkdir(parents=True)
  for name in ('MixCut.CliBridge.exe','MixCut.CliBridge.dll'):
   (bridge_build/name).write_bytes(b'bridge');(bridge_install/name).write_bytes(b'bridge')
  shutil.copyfile(r/'矩阵制片/程序/MixCut/MixCut.dll',bridge_install/'MixCut.dll')
  side=project/'sidecar';side.mkdir(parents=True); shipped=r/'矩阵制片/程序/MixCut/sidecar';shipped.mkdir(parents=True)
  runtime=r/'runtime/sidecar';release=runtime/'releases/0123456789abcdef';release.mkdir(parents=True);(runtime/'current.txt').write_text('0123456789abcdef',encoding='ascii')
  names=['setup.ps1','mixcut_sidecar.py','publishing.py','publish_events.py','publish_receipt.py','sau_conf.py','apply_patches.py','douyin_profile.py']
  for name in names:
   (side/name).write_bytes(b'sidecar');(shipped/name).write_bytes(b'sidecar');(release/name).write_bytes(b'sidecar')
  registry=r/'矩阵制片/content/sync_features.json';d=json.loads(registry.read_text(encoding='utf8'));d['registered_cli']=['mixcut_cli.py'];d['registered_sidecar']=names;registry.write_text(json.dumps(d,ensure_ascii=False),encoding='utf8')
  for dst in (r/'矩阵制片/程序/MixCut/Resources/Brand/sync_features.json',project/'src/MixCut/Resources/Brand/sync_features.json'): shutil.copyfile(registry,dst)
  shutil.copytree(r/'矩阵制片/程序/MixCut/Resources/Prompts',bridge_install/'Resources/Prompts')
  source_content=r/'矩阵制片/content'
  bridge_brand=bridge_install/'Resources/Brand';bridge_brand.mkdir(parents=True,exist_ok=True)
  for file in source_content.iterdir():
   if file.is_file() and file.suffix in ('.py','.json','.cjs'):shutil.copyfile(file,bridge_brand/file.name)
  canonical=source_content.parent/'delivery.py';canonical.write_text('# shared delivery',encoding='utf8')
  for target in (project/'src/MixCut/Resources/delivery.py',r/'矩阵制片/程序/MixCut/Resources/delivery.py',bridge_install/'Resources/delivery.py'):
   shutil.copyfile(canonical,target)
  paths={'root':str(r/'runtime'),'sidecar':str(r/'runtime/sidecar'),'database':str(r/'runtime/mixcut.db')}
  reply=types.SimpleNamespace(returncode=0,stdout=json.dumps({'ok':True,'result':paths}).encode())
  with patch.dict('os.environ',{'MIXCUT_DATA_ROOT':str(r/'runtime')}),patch.object(check_sync.subprocess,'check_output',return_value=str(installed_cli/'mixcut_cli.py')),patch.object(check_sync.subprocess,'run',return_value=reply):
   self.assertFalse([x for x in check_sync.audit(r)['issues'] if x['severity']=='error'])
   (release/'publishing.py').write_bytes(b'changed')
   (bridge_install/'MixCut.CliBridge.dll').write_bytes(b'changed')
   (installed_cli/'mixcut_cli.py').write_text('changed',encoding='utf8')
   (r/'矩阵制片/程序/MixCut/MixCut.dll').write_bytes(b'changed')
   messages=[x['message'] for x in self.issues('installed_resources')]
   self.assertTrue(any('运行中的发布 sidecar' in x for x in messages))
   self.assertTrue(any('CLI bridge' in x for x in messages))
   self.assertTrue(any('已安装 CLI' in x for x in messages))
   self.assertTrue(any('安装程序与构建输出' in x for x in messages))
 def test_refuse_overwrite(self):
  p=self.root/'万物荟/WWHP/.agents/skills/rewrite-wanwuhui-videos/SKILL.md';p.write_text('独立修改',encoding='utf-8')
  self.assertTrue(sync_rules.run(self.root,True));self.assertEqual(p.read_text(encoding='utf-8'),'独立修改')
 def test_source_changes_propagate(self):
  p=self.root/'.agents/skills/rewrite-wanwuhui-videos/SKILL.md';p.write_text(p.read_text(encoding='utf-8')+'\n新增规则。\n',encoding='utf-8')
  self.assertTrue(sync_rules.run(self.root));self.assertEqual(sync_rules.run(self.root,True),[]);self.assertEqual(sync_rules.run(self.root),[])
 def test_call_and_limits(self):
  p=self.root/'矩阵制片/content/v2_batches.py';p.write_text(p.read_text(encoding='utf-8').replace('result = render_variant(', 'result = other_render('),encoding='utf-8')
  self.assertTrue(self.issues('shared_functions'))
  p=self.root/'WHFactory/project/work/mixcut-windows-main/src/MixCut/Services/Publishing/PublishingDb.cs';p.parent.mkdir(parents=True,exist_ok=True);p.write_text('Stage == "new" ? 2 : 3',encoding='utf-8')
  self.assertTrue(any('旧发布配额' in x['message'] for x in self.issues('publishing_limits')))
 def test_unregistered_module(self):
  (self.root/'矩阵制片/content/new_feature.py').write_text('',encoding='utf-8');self.assertTrue(self.issues('manifest'))
 def test_missing_module(self):
  (self.root/'矩阵制片/程序/MixCut/Resources/Brand/v2_video.py').unlink();self.assertTrue(self.issues('installed_resources'))

if __name__=='__main__':unittest.main()


class RewriteSyncGuardTests(unittest.TestCase):
 def test_detect_same_id_rewrite_regression(self):
  self.assertTrue(check_sync.rewrite_auto_queue_present((Path(__file__).parent/'studio.py').read_text('utf8')))
  self.assertFalse(check_sync.rewrite_auto_queue_present("new_drafts = [v for v in result['variants'] if v['id'] not in current_ids]"))
