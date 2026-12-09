"""Offline publishing form fixtures. No platform account or network is used."""
import asyncio
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'sidecar'))
import publish_events as events
from playwright.async_api import async_playwright

CHROME = Path('F:/codex/WechatVideo/_kit/apps/Chrome/chrome.exe')
HTML = '''<!doctype html><html><body>
<div class="publish-mention-wrapper-LWv5ed"><input placeholder="作品标题" value="测试标题">
<div class="zone-container" contenteditable="true">测试描述 #话题 </div></div>
<div id="suggestion" role="listbox">话题建议</div><div class="shepherd-element">引导层</div>
<button id="ai" role="switch" aria-checked="false">AI生成</button>
<button id="submit">发布</button>
<script>window.clicks=0;document.getElementById('submit').onclick=()=>window.clicks++;
document.getElementById('ai').onclick=()=>document.getElementById('ai').setAttribute('aria-checked','true');
document.addEventListener('keydown',e=>{if(e.key==='Escape')document.getElementById('suggestion')?.remove()});</script>
</body></html>'''

class PublishingGuard(unittest.IsolatedAsyncioTestCase):
 async def asyncSetUp(self):
  self.p=await async_playwright().start();self.browser=await self.p.chromium.launch(executable_path=str(CHROME),headless=True)
  self.page=await self.browser.new_page();await self.page.set_content(HTML)
  events.expected_metadata=('douyin','测试标题','测试描述',['话题']);events.screenshot=None
  events.form_receipt={};events.prepare_only=True;events.declare_ai=True;events.require_public=False
  events.attempted=False;events.submitted=False;events.pre_submit_errors=0
 async def asyncTearDown(self):
  await self.browser.close();await self.p.stop()
 async def test_wrapper_survives_dropdown_close_and_prepare_never_clicks(self):
  await events.dismiss_topic_suggestions(self.page)
  self.assertEqual(await self.page.locator('.publish-mention-wrapper-LWv5ed input').count(),1)
  self.assertEqual(await self.page.locator('.publish-mention-wrapper-LWv5ed [contenteditable]').count(),1)
  self.assertEqual(await self.page.locator('[role=listbox]').count(),0)
  self.assertEqual(await self.page.locator('.shepherd-element').count(),1)
  with self.assertRaises(events.PrepareOnlyCompleted): await events.submit_once(self.page.locator('#submit'))
  self.assertEqual(await self.page.evaluate('window.clicks'),0)
  self.assertFalse(events.attempted)
  self.assertTrue(events.form_receipt['ai_checked'])
 async def test_declaration_dialog_closes_before_trial_click(self):
  await self.page.set_content("""<div><input placeholder="作品标题" value="测试标题">
  <div class="zone-container" contenteditable="true">测试描述 #话题</div></div>
  <div><span id="summary">自主声明</span><span id="value"></span></div>
  <button id="submit">发布</button><dialog id="dialog"><h2>对作品内容添加声明</h2>
  <button id="select" role="radio" aria-checked="false">内容由AI生成</button>
  <button id="ok">确定</button><button id="cancel">取消</button></dialog>
  <script>
  let d=document.getElementById('dialog'); window.clicks=0;
  document.getElementById('summary').onclick=()=>d.showModal();
  document.getElementById('select').onclick=e=>e.target.setAttribute('aria-checked','true');
  document.getElementById('ok').onclick=()=>{document.getElementById('value').textContent='内容由AI生成';d.close();};
  document.getElementById('cancel').onclick=()=>d.close();
  document.getElementById('submit').onclick=()=>window.clicks++;
  </script>""")
  with self.assertRaises(events.PrepareOnlyCompleted):
   await events.submit_once(self.page.locator('#submit'))
  self.assertFalse(await self.page.locator('#dialog').is_visible())
  self.assertTrue(events.form_receipt['ai_checked'])
  self.assertEqual(await self.page.evaluate('window.clicks'),0)
 async def test_editor_lost_after_ai_is_blocked(self):
  await self.page.evaluate("() => { document.getElementById('ai').onclick=()=>document.querySelector('.publish-mention-wrapper-LWv5ed').remove(); }")
  with self.assertRaises(events.PreSubmitFailure):await events.submit_once(self.page.locator('#submit'))
  self.assertEqual(await self.page.evaluate('window.clicks'),0)
 async def test_uncertain_click_is_never_retried(self):
  events.prepare_only=False
  class Broken:
   def __init__(self,page):self.page=page;self.calls=0
   async def click(self,**kwargs):
    if kwargs.get('trial'):return
    self.calls+=1;raise RuntimeError('uncertain')
  button=Broken(self.page)
  with self.assertRaises(RuntimeError):await events.submit_once(button)
  with self.assertRaises(events.PreSubmitFailure):await events.submit_once(button)
  self.assertEqual(button.calls,1)
 async def test_headless_verification_requests_foreground_without_showing_browser(self):
  events.foreground_mode=False
  await self.page.set_content('<div>请使用小红书扫码登录</div>')
  with self.assertRaises(events.ForegroundRequired):
   await events.wait_for_xhs_form(self.page,'https://creator.xiaohongshu.com/publish/publish')
 async def test_verification_minimizes_via_cdp_only(self):
  class Session:
   def __init__(self):self.commands=[]
   async def send(self, name, params=None):
    self.commands.append((name,params));return {'windowId':42} if name=='Browser.getWindowForTarget' else {}
   async def detach(self):pass
  class Context:
   def __init__(self):self.session=Session()
   async def new_cdp_session(self,page):return self.session
  class Page:
   def __init__(self):self.context=Context()
  page=Page();await events.minimize_after_verification(page)
  self.assertEqual(page.context.session.commands[1],('Browser.setWindowBounds',{'windowId':42,'bounds':{'windowState':'minimized'}}))
 def test_pre_submit_retry_bound(self):
  events.attempted=False;events.pre_submit_errors=0
  events.pre_submit_error(RuntimeError('one'));events.pre_submit_error(RuntimeError('two'))
  with self.assertRaises(events.PreSubmitFailure):events.pre_submit_error(RuntimeError('three'))
  self.assertEqual(events.pre_submit_errors,3)
if __name__=='__main__':unittest.main()
