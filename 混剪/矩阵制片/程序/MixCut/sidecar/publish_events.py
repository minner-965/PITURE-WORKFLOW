"""Local evidence and explicit operator interaction around SAU's video flow."""
import asyncio
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
import re
import sys
import time
from uuid import uuid4
from urllib.parse import urlsplit, urlunsplit

screenshot = None
post_url = ""
submitted = False
attempted = False
auth_invalid_confirmed = False
account_abnormal_confirmed = False
sms_deadline = None
transfer_error = ""
direct_connection = False
require_public = False
expected_work = None
expected_metadata = None
declare_ai = True
form_receipt = {}
manager_receipt = {}
submit_work_ids = set()
submit_started_at = None
prepare_only = False
foreground_mode = False
start_time = time.monotonic()
current_stage = "initializing"
pre_submit_errors = 0
douyin_account = ""
verification_status = ""
verification_phase = ""
verification_screenshot = ""

def progress(stage, **details):
    global current_stage
    current_stage = stage
    print("EVENT " + json.dumps({"stage":stage,"elapsed_ms":int((time.monotonic()-start_time)*1000),**details},ensure_ascii=False,separators=(',',':')), file=sys.__stderr__, flush=True)

class PreSubmitFailure(RuntimeError):
    pass

class PrepareOnlyCompleted(Exception):
    pass

class ForegroundRequired(PreSubmitFailure):
    pass

class DouyinVerificationPending(PreSubmitFailure):
    pass


_DOUYIN_CHALLENGE = ('iframe[src*="captcha" i], #captcha-verify-image, [id^="captcha_container"], '
                     '[id^="verify-bar-code"], [class*="secsdk-captcha-drag" i], input[placeholder*="验证码"]')
_DOUYIN_CHALLENGE_TEXT = re.compile(r'请完成(?:下方)?(?:安全|身份)?验证|请拖动滑块|完成安全验证|请按顺序点击|请输入(?:手机|短信)验证码')


async def douyin_verification(page, phase):
    global verification_status, verification_phase, verification_screenshot
    if page.is_closed():
        return 0.0
    found = False
    for frame in page.frames:
        if frame.is_detached():
            continue
        try:
            for locator in (frame.locator(_DOUYIN_CHALLENGE), frame.get_by_text(_DOUYIN_CHALLENGE_TEXT)):
                for item in await locator.all():
                    if await item.is_visible():
                        found = True
                        break
                if found:
                    break
        except Exception:
            if not frame.is_detached():
                raise
        if found:
            break
    if not found:
        return 0.0
    verification_status, verification_phase = 'waiting', phase
    progress('captcha_required', detail=phase, value=douyin_account)
    try:
        shot = screenshot or Path(os.environ['MIXCUT_SIDECAR_STATE']) / 'verification' / (uuid4().hex + '.png')
        shot.parent.mkdir(parents=True, exist_ok=True)
        await page.screenshot(path=str(shot), timeout=5000)
        verification_screenshot = str(shot)
    except Exception as error:
        progress('captcha_screenshot_error', detail=type(error).__name__, value=douyin_account)
    progress('captcha_pending', detail=phase, value=douyin_account)
    raise DouyinVerificationPending('抖音要求安全验证，任务已停在待处理。')


async def douyin_step(page, phase, operation):
    running = asyncio.create_task(operation)
    try:
        while not running.done():
            await douyin_verification(page, phase)
            await asyncio.wait((running,), timeout=.75)
        await douyin_verification(page, phase)
        return running.result()
    finally:
        if not running.done():
            running.cancel()
        await asyncio.gather(running, return_exceptions=True)

def pre_submit_error(error):
    global pre_submit_errors
    if attempted: raise PreSubmitFailure("已尝试提交，结果不确定；禁止重复点击。") from error
    pre_submit_errors += 1
    progress("pre_submit_error", count=pre_submit_errors, error_type=type(error).__name__)
    if pre_submit_errors >= 3: raise PreSubmitFailure("提交前连续三次异常，已停止。") from error


AI_LABEL = re.compile(r"^(?:(?:本(?:作品|视频|笔记)|该(?:作品|内容)|作品|视频|笔记|内容)[：:，,、\s]*)?(?:含(?:有|部分)?|包含|(?:内容)?由|使用(?:了)?|(?:内容)?为)?\s*(?:AI|人工智能|AIGC)\s*(?:生成(?:合成)?|创作|制作|合成)(?:的)?(?:内容|作品|视频|创作)?[。！]?$", re.I)


async def ai_control(page):
    async def find():
        for frame in page.frames:
            if frame.is_detached():
                continue
            for role in ("checkbox", "switch", "radio", "option", "menuitemradio"):
                for control in await frame.get_by_role(role, name=AI_LABEL).all():
                    if await control.is_visible():
                        return control
        return None
    control = await find()
    if control is not None:
        return control
    opener_pattern = re.compile(r"^(?:作品声明|内容声明|创作声明|作者声明|自主声明|作品类型声明|添加声明)(?:[（(]选填[）)])?$")
    for frame in page.frames:
        for opener in await frame.get_by_text(opener_pattern).all():
            if await opener.is_visible():
                await opener.click(timeout=4000)
                control = await find()
                if control is not None:
                    return control
    return None


async def selected_ai(control):
    for key in ("aria-checked", "aria-selected"):
        value = await control.get_attribute(key, timeout=2000)
        if value is not None:
            return value == "true"
    try:
        return await control.is_checked(timeout=2000)
    except Exception:
        return False


async def declaration_dialog(page):
    heading = page.get_by_text("对作品内容添加声明", exact=True)
    if not await heading.first.is_visible():
        return None
    return heading.first.locator(
        "xpath=ancestor::*[.//button[normalize-space(.)='确定'] and .//button[normalize-space(.)='取消']][1]"
    )


async def douyin_declaration_summary(page):
    label = page.get_by_text("自主声明", exact=True).first
    if not await label.is_visible():
        return False
    summary = label.locator("xpath=ancestor::*[.//*[normalize-space(.)='内容由AI生成']][1]")
    return await summary.count() > 0 and await declaration_dialog(page) is None


async def ensure_ai_declaration(page):
    douyin = expected_metadata and expected_metadata[0] == 'douyin'
    if douyin and await douyin_declaration_summary(page):
        return True
    control = await ai_control(page)
    dialog = await declaration_dialog(page) if douyin else None
    if control is None:
        if dialog is not None:
            await dialog.get_by_role("button", name="取消", exact=True).click(timeout=4000)
            await dialog.wait_for(state="hidden", timeout=4000)
        return False
    if not await selected_ai(control):
        await control.click(timeout=5000)
    verified = await selected_ai(control)
    if dialog is not None:
        await dialog.get_by_role("button", name="确定" if verified else "取消", exact=True).click(timeout=5000)
        await dialog.wait_for(state="hidden", timeout=5000)
        return verified and await douyin_declaration_summary(page)
    return verified


async def verify_upload_form(page, repair=True):
    platform, title, description, tags = expected_metadata
    title_field = {"douyin": 'input[placeholder*="作品标题"]', "xiaohongshu": 'input[placeholder*="标题"]',
                   "channels": 'input[placeholder*="短标题"]'}[platform]
    body_field = {"douyin": 'div.zone-container[contenteditable="true"]', "xiaohongshu": '[contenteditable="true"]',
                  "channels": '.input-editor[contenteditable="true"],.input-editor [contenteditable="true"]'}[platform]
    for frame in page.frames:
        if frame.is_detached():
            continue
        heading = frame.locator(title_field + ':visible').first
        if not await heading.is_visible():
            continue
        if await heading.input_value() != title:
            raise RuntimeError("平台标题框和排期标题不一致，已停止提交。")
        body = frame.locator(body_field).filter(visible=True).first
        if not await body.is_visible():
            continue
        original = await body.inner_text()
        if repair and description and description not in original:
            await body.press("Home")
            await body.press("Control+Home")
            await page.keyboard.insert_text(description + "\n")
        observed = await body.inner_text()
        if description and description not in observed:
            raise RuntimeError("发布描述未能在平台编辑区回读，已停止提交。")
        # A suggestion elsewhere on the page is not evidence of a topic in the post.
        confirmed_tags = [tag for tag in tags if re.search(r"#" + re.escape(tag) + r"(?!\w)", observed)]
        missing_tags = [tag for tag in tags if tag not in confirmed_tags]
        if repair:
            progress("title_verified")
            progress("description_verified")
            progress("topics_verified", value=len(confirmed_tags))
        return {"title": title, "description": description, "hashtags": confirmed_tags,
                "missing_tags": missing_tags, "pending_items": ["需补话题 #" + tag for tag in missing_tags]}
    raise RuntimeError("无法回读平台标题和描述框，已停止提交。")


async def form_snapshot(page, label):
    """Read, never mutate, the input and editable content before and after UI interactions."""
    if not expected_metadata: return None
    platform=expected_metadata[0]
    title_selector={"douyin":'input[placeholder*="作品标题"]',"xiaohongshu":'input[placeholder*="标题"]',"channels":'input[placeholder*="短标题"]'}[platform]
    body_selector={"douyin":'div.zone-container[contenteditable="true"]',"xiaohongshu":'[contenteditable="true"]',"channels":'.input-editor[contenteditable="true"],.input-editor [contenteditable="true"]'}[platform]
    for frame in page.frames:
        if frame.is_detached(): continue
        title=frame.locator(title_selector+':visible').first; body=frame.locator(body_selector).filter(visible=True).first
        if await title.is_visible() and await body.is_visible():
            state={"title":await title.input_value(),"body":await body.inner_text()}
            if screenshot:
                proof=Path(screenshot).with_suffix("."+label+".png")
                proof.parent.mkdir(parents=True,exist_ok=True)
                await page.screenshot(path=str(proof),timeout=8000)
                state["screenshot"]=str(proof)
            return state
    raise PreSubmitFailure("标题或编辑器不可见，已停止提交。")

async def dismiss_topic_suggestions(page):
    """Escape a visible dropdown only; an editor wrapper is never removed or hidden."""
    candidates=page.locator('[role="listbox"]:visible, [role="menu"]:visible, [class*="mention-dropdown"]:visible')
    if not await candidates.count(): return
    before=await form_snapshot(page,"before-dropdown")
    for i in range(await candidates.count()):
        item=candidates.nth(i)
        is_safe=await item.evaluate("el => !el.matches('[contenteditable=true],input,textarea') && !el.querySelector('[contenteditable=true],input,textarea')")
        if is_safe:
            await page.keyboard.press("Escape")
            break
    after=await form_snapshot(page,"after-dropdown")
    if before and after and (before['title']!=after['title'] or before['body']!=after['body']):
        raise PreSubmitFailure("关闭话题菜单后编辑内容发生变化，已停止提交。")
    form_receipt['dropdown_snapshot']={"before":before,"after":after}
    progress("dropdown_checked")


def douyin_network_args():
    return ["--no-proxy-server"] if direct_connection else []


class ManualVerificationTimeout(RuntimeError):
    pass


async def minimize_after_verification(page):
    """Minimize the same Chromium window after the user finishes official verification."""
    try:
        session=await page.context.new_cdp_session(page)
        try:
            window=await session.send("Browser.getWindowForTarget")
            await session.send("Browser.setWindowBounds", {"windowId":window["windowId"],"bounds":{"windowState":"minimized"}})
        finally:
            await session.detach()
        progress("verification_completed_window_minimized")
    except Exception as error:
        raise PreSubmitFailure("验证完成后无法收起浏览器，已停止提交。") from error


async def wait_for_xhs_form(page, publish_url):
    """Wait for a person to complete the official security check in this upload browser."""
    gate_text = re.compile(r"Security Verification|Scan with logged-in|安全验证|身份验证|扫码登录|短信登录|请使用小红书.*扫", re.I)
    upload = page.locator("input.upload-input, input[type=file][accept*='video']").first
    clock = asyncio.get_running_loop()
    deadline = clock.time() + 45
    requested = False
    returned = False
    while clock.time() < deadline:
        if page.is_closed():
            raise RuntimeError("小红书发布窗口已关闭，尚未选择视频。")
        gate = False
        navigating = False
        for frame in page.frames:
            if frame.is_detached():
                navigating = True
                continue
            try:
                if await frame.get_by_text(gate_text).first.is_visible():
                    gate = True
                    break
            except Exception as error:
                if not frame.is_detached() and not any(text in str(error) for text in
                        ("Frame was detached", "Execution context was destroyed", "because of a navigation")):
                    raise
                navigating = True
        if gate and not requested:
            if not foreground_mode: raise ForegroundRequired("平台需要人工验证，请在应用中打开前台验证。")
            requested = True
            deadline = clock.time() + 600
            await page.bring_to_front()
            print("EVENT xhs_scan_required", file=sys.__stderr__, flush=True)
        if not gate and not navigating:
            try:
                if await upload.count():
                    if requested:
                        await minimize_after_verification(page)
                        print("EVENT xhs_form_ready", file=sys.__stderr__, flush=True)
                    return upload
                if requested and not returned and "/publish/" not in urlsplit(page.url).path:
                    if await page.get_by_text("笔记管理", exact=True).first.is_visible():
                        await page.goto(publish_url, wait_until="domcontentloaded", timeout=30000)
                        returned = True
            except Exception as error:
                if not any(text in str(error) for text in
                        ("Frame was detached", "Execution context was destroyed", "because of a navigation", "net::ERR_ABORTED")):
                    raise
        await asyncio.sleep(0.8)
    if requested:
        raise ManualVerificationTimeout("小红书安全扫码等待已结束，尚未提交笔记。")
    raise RuntimeError("小红书上传页未显示视频选择框，尚未提交笔记。")


async def manual_sms(field):
    global sms_deadline
    if douyin_account:
        await douyin_verification(field.page, "submit")
        raise DouyinVerificationPending("抖音要求短信验证，任务已停在待处理。")
    loop = asyncio.get_running_loop()
    if not foreground_mode: raise ForegroundRequired("平台需要短信验证，请在应用中打开前台验证。")
    if sms_deadline is None:
        sms_deadline = loop.time() + 600
        print("EVENT sms_required", file=sys.__stderr__, flush=True)
    seconds = sms_deadline - loop.time()
    if seconds <= 0:
        raise ManualVerificationTimeout("短信验证等待超过 10 分钟")
    try:
        await field.wait_for(state="hidden", timeout=int(seconds * 1000))
        await minimize_after_verification(field.page)
    except Exception as exc:
        raise ManualVerificationTimeout("请在平台窗口完成短信验证后重新确认任务") from exc


async def submit_once(button):
    global submitted, attempted, form_receipt, submit_started_at
    if attempted: raise PreSubmitFailure("已尝试提交，禁止再次点击。")
    page=button.page
    if douyin_account: await douyin_verification(page, 'form')
    if expected_metadata:
        progress("form_verification")
        form_receipt.update(await verify_upload_form(page))
        form_receipt["ai_requested"] = declare_ai
        form_receipt["before_ai"] = await form_snapshot(page,"before-ai")
        form_receipt["ai_checked"] = False
        if declare_ai:
            form_receipt["ai_checked"] = await ensure_ai_declaration(page)
            if not form_receipt["ai_checked"]: form_receipt["pending_items"].append("需补 AI 声明")
        form_receipt["after_ai"] = await form_snapshot(page,"after-ai")
        if any(form_receipt["before_ai"][key] != form_receipt["after_ai"][key] for key in ("title","body")):
            raise PreSubmitFailure("AI 声明操作改变了标题或描述，已停止提交。")
        await verify_upload_form(page,repair=False)
        progress("ai_and_form_verified")
    if require_public: await verify_public(page)
    if expected_metadata:
        await verify_upload_form(page,repair=False)
        form_receipt["before_submit"] = await form_snapshot(page,"before-submit")
        if any(form_receipt["after_ai"][key] != form_receipt["before_submit"][key] for key in ("title","body")):
            raise PreSubmitFailure("提交前标题或描述发生变化，已停止提交。")
        if declare_ai and form_receipt["ai_checked"] and expected_metadata[0] == "douyin":
            if not await douyin_declaration_summary(page):
                control = await ai_control(page)
                if control is not None and await declaration_dialog(page) is None:
                    form_receipt["ai_checked"] = await selected_ai(control)
                else:
                    form_receipt["ai_checked"] = await ensure_ai_declaration(page)
            if not form_receipt["ai_checked"]:
                form_receipt["pending_items"].append("需补 AI 声明")
        if await declaration_dialog(page) is not None:
            raise PreSubmitFailure("自主声明弹窗仍拦住发布按钮，尚未提交。")
    # A trial verifies actual pointer reception with no click.
    if douyin_account: await douyin_verification(page, 'submit')
    await button.click(trial=True, timeout=8000)
    progress("publish_button_ready")
    if prepare_only:
        progress("prepared")
        raise PrepareOnlyCompleted("仅准备验证，未点击发布。")
    attempted = True
    submit_started_at = time.time()
    progress("submit_attempted")
    print("EVENT publish_submit_attempted_once", file=sys.__stderr__, flush=True)
    await button.click(timeout=10000)
    if douyin_account: await douyin_verification(page, 'submit')
    submitted = True
    progress("submit_clicked")


async def verify_public(page):
    """Select the official public radio and verify its selected state before submit."""
    pattern = re.compile(r"^(?:公开(?:[\s：:（(].*)?|所有人可见(?:[\s：:（(].*)?|所有人)$")
    radio = page.get_by_role("radio", name=pattern)
    if await radio.count() == 0:
        for label in (re.compile(r"谁可以看"), re.compile(r"高级设置")):
            toggles = page.get_by_role("button", name=label)
            if await toggles.count() == 1 and await toggles.first.is_visible():
                if await toggles.first.get_attribute("aria-expanded") != "true":
                    await toggles.first.click(timeout=5000)
                if await radio.count():
                    break
    if await radio.count() != 1:
        raise ManualVerificationTimeout("无法唯一定位抖音公开范围控件，未提交。")
    item = radio.first
    if not await item.is_checked():
        await item.check(timeout=10000)
    if not await item.is_checked():
        raise ManualVerificationTimeout("抖音公开范围未确认，未提交。")
    print("EVENT douyin_public_verified", file=sys.__stderr__, flush=True)


pending_transfers = {}
largest_transfer = 0


def is_transfer(request):
    """Media transfer and upload-API requests, including those a page Worker issues.
    The creator page path itself contains "upload", so only hosts and non-GET calls count."""
    u = urlsplit(request.url)
    host = (u.hostname or "").lower()
    if not host or request.resource_type not in ("xhr", "fetch", "other"):
        return False
    return (request.method == "PUT" or host.startswith(("tos-", "vod.")) or "upload" in host
            or (request.method != "GET" and "upload" in u.path.lower()))


def record_transfer_error(request, detail):
    """Retain a transfer host and error code. Signed URLs and request data stay in the browser.
    The first error is kept: later ones are usually retries or cancellations caused by it."""
    global transfer_error
    pending_transfers.pop(id(request), None)
    if transfer_error or not detail or not is_transfer(request):
        return
    if re.fullmatch(r"net::ERR_[A-Z0-9_]+|HTTP [45]\d\d|业务码 [\w.-]{1,40}", detail):
        transfer_error = f"{urlsplit(request.url).hostname} {detail}"


def business_code(data):
    """vodupload replies {"code": 2000}; the VOD OpenAPI wraps errors in ResponseMetadata.Error."""
    if not isinstance(data, dict):
        return ""
    if "code" in data and data["code"] not in (2000, "2000"):
        return str(data["code"])
    error = (data.get("ResponseMetadata") or {}).get("Error") if isinstance(data.get("ResponseMetadata"), dict) else None
    if isinstance(error, dict) and (error.get("CodeN") or error.get("Code")):
        return str(error.get("CodeN") or error.get("Code"))
    return ""


async def check_transfer_response(response):
    """HTTP 200 with a business error code used to pass unnoticed."""
    if response.status >= 400:
        record_transfer_error(response.request, f"HTTP {response.status}")
        return
    if not is_transfer(response.request) or "json" not in (response.headers.get("content-type") or ""):
        return
    try:
        code = business_code(await response.json())
    except Exception:
        return
    if code:
        record_transfer_error(response.request, f"业务码 {code}")


async def capture_submit_response(response):
    """Read exact IDs only from successful creator publish POST replies, never JS numbers."""
    if not attempted or not expected_work or expected_work[0] != 'douyin': return
    u=urlsplit(response.url)
    if u.scheme!='https' or u.hostname!='creator.douyin.com' or response.request.method!='POST': return
    if not re.search(r'(?:publish|create|/post)(?:/|$|_)',u.path,re.I): return
    if response.status != 200: return
    try:
        data=json.loads(await response.text())
        if not isinstance(data,dict) or data.get('status_code') not in (0,'0'): return
        candidates=[data]
        for key in ('data','aweme','item'):
            if isinstance(data.get(key),dict): candidates.append(data[key])
        for item in candidates:
            uid=item.get('aweme_id')
            if isinstance(uid,str) and re.fullmatch(r'\d{15,22}',uid):submit_work_ids.add(uid)
    except Exception:
        return


async def note_finished(request):
    global largest_transfer
    if pending_transfers.pop(id(request), None) is not None:
        try:
            largest_transfer = max(largest_transfer, (await request.sizes())["requestBodySize"])
        except Exception:
            pass


def transfer_failure(reason):
    if transfer_error:
        detail = f" 上传连接报告 {transfer_error}。"
    elif stalled := [r for r, since in pending_transfers.values() if time.monotonic() - since >= 10]:
        # Only requests open for a while: a reply whose body is still draining is not a stall.
        detail = f" 有 {len(stalled)} 个上传请求超过 10 秒未结束（{urlsplit(stalled[0].url).hostname}）。"
    elif largest_transfer:
        detail = f" 上传节点收到的最大请求为 {largest_transfer} 字节。"
    else:
        detail = ""
    return RuntimeError(f"{reason}，尚未提交发布。{detail}")


async def wait_for_douyin_upload(page, stall_seconds=180):
    """Wait for the creator page to finish this file before the single submission."""
    cards = page.locator('[class^="long-card"], .progress-div')
    complete = cards.get_by_text(re.compile(r"^(重新上传|上传成功|上传完成|更换视频)$"))
    error = page.get_by_text(re.compile(r"^(?:视频|文件)?(?:上传失败|解析失败|格式不支持)(?:$|[，,。：:！!])"))
    parsing = page.get_by_text(re.compile(r"^文件解析中"))
    percent = cards.get_by_text(re.compile(r"^\s*(?:100|\d{1,2})(?:\.\d+)?\s*%\s*$"))
    last = None
    since = time.monotonic()
    while True:
        if douyin_account: await douyin_verification(page, 'upload')
        if await error.first.is_visible():
            visible = await error.first.inner_text()
            reason = next((word for word in ("上传失败", "解析失败", "格式不支持") if word in visible), "上传失败")
            raise transfer_failure(f"抖音提示「{reason}」")
        is_parsing = await parsing.first.is_visible()
        try:  # The label disappears when the transfer completes; a vanished label means no value.
            value = (await percent.first.inner_text(timeout=1000)).strip() if await percent.first.is_visible() else ""
        except Exception:
            value = ""
        transferring = bool(value) and float(value.rstrip("%").strip()) < 100
        if not is_parsing and not transferring and await complete.first.is_visible():
            return
        status = ("文件解析中" if is_parsing else "等待视频上传完成", value)
        if status != last:
            last, since = status, time.monotonic()
            if value:
                progress("upload_progress", percent=float(value.rstrip("%").strip()))
        elif (is_parsing or transferring) and time.monotonic() - since >= stall_seconds:
            progress = f"（{value}）" if value else ""
            raise transfer_failure(f"抖音{status[0]}{progress}，连续 {stall_seconds:g} 秒无进展")
        await asyncio.sleep(1)


async def auth_invalid(page):
    global auth_invalid_confirmed, account_abnormal_confirmed
    if page is not None and not page.is_closed():
        try:
            alerts = await page.get_by_role('alert').all_text_contents()
            exact = {value.strip(' 。！') for value in alerts}
            account_abnormal_confirmed |= bool(exact & {'账号异常','当前账号异常','账号已被封禁','当前账号已被封禁'})
        except Exception:
            pass
    if page is not None and not page.is_closed():
        try:
            if await page.get_by_text("手机号登录").count() or await page.get_by_text("扫码登录").count() or "/login" in page.url.lower():
                auth_invalid_confirmed = True
        except Exception:
            pass
    if screenshot and page is not None and not page.is_closed():
        try:
            Path(screenshot).parent.mkdir(parents=True, exist_ok=True)
            await page.screenshot(path=str(screenshot), timeout=5000)
        except Exception:
            pass
    return False


def public_url(raw):
    try:
        u = urlsplit(raw)
        patterns = {
            "www.douyin.com": r"/(?:share/)?video/\d+/?", "v.douyin.com": r"/[A-Za-z0-9_-]+/?",
            "www.iesdouyin.com": r"/share/video/\d+/?", "www.xiaohongshu.com": r"/(?:explore|discovery/item)/[0-9a-fA-F]+",
            "xhslink.com": r"/(?:[a-z]/)?[A-Za-z0-9_-]+/?", "xhslink.cn": r"/(?:[a-z]/)?[A-Za-z0-9_-]+/?",
            "weixin.qq.com": r"/sph/[A-Za-z0-9_-]+"
        }
        if u.scheme == "https" and re.fullmatch(patterns.get(u.hostname, r"(?!)"), u.path):
            return urlunsplit(("https", u.hostname, u.path, "", ""))
    except ValueError:
        pass
    return ""


@asynccontextmanager
async def record_page(page):
    global post_url, transfer_error, largest_transfer, manager_receipt, submit_started_at
    transfer_error, largest_transfer = "", 0
    submit_work_ids.clear(); submit_started_at = None
    pending_transfers.clear()
    def on_request(request):
        if is_transfer(request):
            pending_transfers[id(request)] = (request, time.monotonic())
    def on_failed(request):
        record_transfer_error(request, request.failure)
    pending_ids=set()
    def on_submit_response(response):
        task=asyncio.create_task(capture_submit_response(response))
        pending_ids.add(task); task.add_done_callback(pending_ids.discard)
    listeners = (("request", on_request), ("requestfailed", on_failed),
                 ("requestfinished", note_finished), ("response", check_transfer_response), ("response", on_submit_response))
    for name, handler in listeners:
        page.on(name, handler)
    try:
        yield
        if not submitted or "login" in page.url.lower():
            raise RuntimeError("平台未确认本次发布，请人工核对作品列表")
        post_url = public_url(page.url)
        if not post_url:
            try:
                links = page.get_by_role("dialog").get_by_role("link", name=re.compile("查看[作笔视]"))
                if await links.count() == 1:
                    post_url = public_url(await links.first.get_attribute("href", timeout=1500) or "")
            except Exception:
                pass  # A missing optional link does not invalidate a confirmed post.
        if pending_ids: await asyncio.gather(*tuple(pending_ids),return_exceptions=True)
        if expected_work and not page.is_closed():
            try:
                from publish_receipt import read_manager
                from publish_events import expected_metadata
                work_id=next(iter(submit_work_ids)) if len(submit_work_ids)==1 else None
                description=expected_metadata[2] if expected_metadata else None
                receipt = await asyncio.wait_for(read_manager(page, *expected_work, description=description,
                    posted_after=submit_started_at, work_id=work_id), timeout=35)
                manager_receipt = receipt
                if receipt.get("status") == "found":
                    post_url = receipt.get("post_url", "") or post_url
            except Exception:
                pass  # The original platform success stands when moderation or navigation delays the link.
    except PrepareOnlyCompleted:
        raise
    except BaseException:
        await auth_invalid(page)
        raise
    finally:
        for name, handler in listeners:
            page.remove_listener(name, handler)
