"""Exercise the operator event, one submission and failure screenshot on a local page."""
import asyncio
import io
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

release = Path(sys.prefix).resolve().parent
sys.path.insert(0, str(release))
os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(release / "browsers")
import publish_events as events
from publishing import account_action, dispatch, parser_for
from patchright.async_api import async_playwright


async def verify_session_replacement(folder):
    def resolve(platform, key):
        return folder / f"{platform}_{key}.json"

    async def login(key, headless):
        assert key != "account" and headless is False
        resolve("tencent", key).write_text("new-test-session")
        return {"success": True}

    async def check(key):
        return resolve("tencent", key).read_text() == "new-test-session"

    async def cancelled(key, headless):
        resolve("tencent", key).write_text("unverified")
        return {"success": False}

    account = SimpleNamespace(platform="channels", account="account")
    upstream = SimpleNamespace(resolve_account_file=resolve, login_tencent_account=login, check_tencent_account=check)
    saved = resolve("tencent", "account")
    saved.write_text("existing-test-session")
    code, reply = await account_action("login", account, upstream)
    assert code == 0 and reply["data"]["logged_in"] and await check("account")
    upstream.login_tencent_account = cancelled
    code, reply = await account_action("login", account, upstream)
    assert code == 1 and not reply["data"] and await check("account")
    assert list(folder.iterdir()) == [saved]


async def verify():
    with tempfile.TemporaryDirectory(prefix="mixcut-publish-evidence-") as tmp:
        await verify_session_replacement(Path(tmp))
        assert not parser_for("check").parse_args(["--platform", "douyin", "--account", "test"]).direct
        assert parser_for("check").parse_args(["--platform", "douyin", "--account", "test", "--direct"]).direct
        code, _ = dispatch(["check", "--platform", "channels", "--account", "test", "--direct"])
        assert code == 1
        assert not events.douyin_network_args()
        with patch.object(events, "direct_connection", True):
            assert events.douyin_network_args() == ["--no-proxy-server"]
        assert not events.douyin_network_args()
        events.screenshot = Path(tmp) / "failed.png"
        async with async_playwright() as api:
            browser = await api.chromium.launch(executable_path=api.chromium.executable_path, headless=True)
            try:
                page = await browser.new_page(offline=True)
                await page.set_content('<iframe srcdoc="<p>Security Verification</p>"></iframe>'
                                       '<input class="upload-input" type="file" accept="video/*">')
                await page.frame_locator("iframe").get_by_text("Security Verification").wait_for()
                capture = io.StringIO()
                with patch.object(sys, "__stderr__", capture):
                    wait_form = asyncio.create_task(events.wait_for_xhs_form(page, "about:blank"))
                    for _ in range(40):
                        if "xhs_scan_required" in capture.getvalue():
                            break
                        await asyncio.sleep(0.05)
                    assert not wait_form.done() and "xhs_scan_required" in capture.getvalue()
                    await page.locator("iframe").evaluate("frame => frame.remove()")
                    form = await asyncio.wait_for(wait_form, 5)
                    assert await form.get_attribute("type") == "file"
                    assert capture.getvalue().count("xhs_scan_required") == 1 and "xhs_form_ready" in capture.getvalue()
                await page.set_content('<div class="long-card-test"><span>0%</span><p>文件解析中，请稍等...</p>'
                                       '<button style="display:none">重新上传</button></div>')
                try:
                    await asyncio.wait_for(events.wait_for_douyin_upload(page, stall_seconds=0), 4)
                    raise AssertionError("Unparsed file was marked ready")
                except RuntimeError as exc:
                    assert "文件解析中（0%）" in str(exc) and "尚未提交发布" in str(exc)
                await page.set_content('<div class="long-card-test"><span>上传失败</span><button>重新上传</button></div>')
                try:
                    async with events.record_page(page):
                        request = SimpleNamespace(url="https://upload.example.test/video?private=test-value", method="PUT", resource_type="xhr")
                        events.record_transfer_error(request, "HTTP 503")
                        await asyncio.wait_for(events.wait_for_douyin_upload(page), 3)
                    raise AssertionError("Failed file was marked ready")
                except RuntimeError as exc:
                    assert "尚未提交发布" in str(exc) and "upload.example.test HTTP 503" in str(exc)
                    assert "test-value" not in str(exc)
                await page.set_content('<div class="long-card-test"><span>100%</span><button>重新上传</button></div>')
                await asyncio.wait_for(events.wait_for_douyin_upload(page), 3)
                await page.set_content(
                    '<div id="operator">Manual local test</div><output id="count">0</output>'
                    '<button onclick="const n=document.querySelector(\'#count\');'
                    'n.textContent=Number(n.textContent)+1">Test</button>'
                )
                captured = io.StringIO()
                with patch.object(sys, "__stderr__", captured):
                    waiting = asyncio.create_task(events.manual_sms(page.locator("#operator")))
                    await asyncio.sleep(0.05)
                    await page.locator("#operator").evaluate("e => e.remove()")
                    await asyncio.wait_for(waiting, 5)
                assert captured.getvalue().strip() == "EVENT sms_required"
                async with events.record_page(page):
                    await events.submit_once(page.get_by_role("button"))
                    await events.submit_once(page.get_by_role("button"))
                assert await page.locator("#count").inner_text() == "1"
                assert not events.post_url
                try:
                    async with events.record_page(page):
                        raise RuntimeError("simulated page failure")
                except RuntimeError as exc:
                    assert str(exc) == "simulated page failure"
                assert events.screenshot.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
                return {"page": "local offline test page", "manualSmsEvents": 1, "nativeButtonClicks": 1, "xhsVerificationFrameReplaced": True,
                        "actualPngOnFailure": True, "simulatedSessionReplacementVerified": True, "perTaskDirectChoice": True,
                        "uploadCardStates": ["parsingAtZero", "failed", "complete"],
                        "realPlatformVerification": False}
            finally:
                await browser.close()


if __name__ == "__main__":
    print(json.dumps(asyncio.run(verify())))
