"""Thin adapters for the pinned social-auto-upload CLI."""
import argparse
import asyncio
import contextlib
import hashlib
import sqlite3
from uuid import UUID
import os
from pathlib import Path
import re
from uuid import uuid4

PLATFORMS = {"douyin": "douyin", "xiaohongshu": "xiaohongshu", "channels": "tencent"}


class Arguments(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def parser_for(command):
    parser = Arguments(prog=command, add_help=False)
    parser.add_argument("--platform", required=True, choices=PLATFORMS)
    parser.add_argument("--account", required=True)
    parser.add_argument("--expected-user-id")
    if command in ("commit-login", "discard-login"):
        parser.add_argument("--staged-session", required=True)
    if command in ("check", "login"):
        parser.add_argument("--expected-display-name")
    if command in ("check", "upload"):
        parser.add_argument("--direct", action="store_true")
    if command == "check":
        parser.add_argument("--screenshot", type=Path)
        parser.add_argument("--find-title")
        parser.add_argument("--find-description")
        parser.add_argument("--posted-after", type=float)
        parser.add_argument("--expect-work-id")
    if command == "upload":
        parser.add_argument("--prepare-only", action="store_true")
        parser.add_argument("--foreground", action="store_true")
        parser.add_argument("--ai-declaration", choices=("on", "off"), default="on")
        parser.add_argument("--require-public", action="store_true")
        parser.add_argument("--file", required=True, type=Path)
        parser.add_argument("--title", required=True)
        parser.add_argument("--desc", default="")
        parser.add_argument("--tags", default="")
        parser.add_argument("--screenshot", required=True, type=Path)
    return parser


async def account_action(command, args, sau):
    import publish_receipt
    publish_receipt.identity = None
    platform = PLATFORMS[args.platform]
    check = getattr(sau, f"check_{platform}_account")
    if command in ('commit-login','discard-login'):
        temporary = args.staged_session
        if not re.fullmatch(r'qr-[0-9a-f]{32}',temporary): raise ValueError('暂存会话标识无效。')
        staged = sau.resolve_account_file(platform,temporary)
        if command == 'discard-login':
            staged.unlink(missing_ok=True)
            return 0, {"ok":True,"data":{},"error":""}
        if not args.expected_user_id or not staged.is_file(): raise ValueError('缺少暂存会话或平台身份。')
        if not await check(temporary) or not publish_receipt.identity or publish_receipt.identity['platform_user_id'] != args.expected_user_id:
            raise ValueError('暂存会话身份已改变，未替换账号。')
        staged.replace(sau.resolve_account_file(platform,args.account))
        return 0, {"ok":True,"data":{"logged_in":True,**publish_receipt.identity},"error":""}
    if command == "login":
        login = getattr(sau, f"login_{platform}_account")
        temporary = f"qr-{uuid4().hex}"
        staged = sau.resolve_account_file(platform, temporary)
        keep = False
        try:
            result = await login(temporary, headless=False)
            if not result.get("success") or not await check(temporary):
                return 1, {"ok":False,"data":{},"error":"扫码未完成或登录状态尚未生效，请重试。"}
            identity = publish_receipt.identity
            if args.platform == 'channels':
                staged.replace(sau.resolve_account_file(platform,args.account))
                return 0, {"ok":True,"data":{"logged_in":True},"error":""}
            if not identity: raise ValueError('无法确认扫码账号身份。')
            keep = True
            return 0, {"ok":True,"data":{"logged_in":True,"staged_session":temporary,**identity},"error":""}
        finally:
            if not keep: staged.unlink(missing_ok=True)
    logged_in = bool(await check(args.account))
    identity = publish_receipt.identity
    if logged_in and args.platform != 'channels':
        if not identity: raise ValueError('无法确认平台账号身份。')
        if args.expected_user_id and identity['platform_user_id'] != args.expected_user_id:
            raise ValueError('当前平台身份与原绑定身份不一致，请重新扫码。')
    if logged_in and getattr(args, "find_title", None):
        from publish_receipt import result
        return 0, {"ok": True, "data": {"logged_in": True, "receipt": result, **(identity or {})}, "error": ""}
    return (0 if logged_in else 1), {
        "ok": logged_in, "data": {"logged_in": logged_in, **(identity or {})}, "error": "" if logged_in else "需要扫码"
    }


def dispatch(argv):
    try:
        args = parser_for(argv[0]).parse_args(argv[1:])
        direct = getattr(args, "direct", False)
        if getattr(args, "require_public", False) and args.platform != "douyin":
            raise ValueError("仅抖音任务支持公开范围核验。")
        if direct and args.platform != "douyin":
            raise ValueError("只有抖音任务支持单次直连。")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", args.account):
            raise ValueError("账号标识无效")
        if argv[0] == "upload" and (not args.file.is_file() or args.file.suffix.lower() != ".mp4" or not args.title.strip()):
            raise ValueError("需要现有 MP4 成片和标题")
    except ValueError as exc:
        return 1, {"ok": False, "data": {}, "error": str(exc)}
    # Platform adapters may print QR data and page details. Keep that output and
    # session material out of the desktop log, and show login in the platform UI.
    with open(os.devnull, "w", encoding="utf-8") as quiet:
        with contextlib.redirect_stdout(quiet), contextlib.redirect_stderr(quiet):
            import sau_cli
            from loguru import logger
            logger.remove()
            import publish_events as events
            import publish_receipt
            publish_receipt.expected_identity = None if argv[0] == 'login' else getattr(args, 'expected_user_id', None)
            publish_receipt.identity_mismatch = False
            events.auth_invalid_confirmed = False
            events.account_abnormal_confirmed = False
            publish_receipt.target = getattr(args, "find_title", None)
            publish_receipt.target_description = getattr(args, "find_description", None)
            publish_receipt.target_posted_after = getattr(args, "posted_after", None)
            publish_receipt.target_work_id = getattr(args, "expect_work_id", None)
            publish_receipt.result = {"status": "unknown"}
            events.prepare_only = getattr(args, "prepare_only", False)
            events.foreground_mode = getattr(args, "foreground", False)
            events.start_time = __import__("time").monotonic()
            events.current_stage = "initializing"
            events.pre_submit_errors = 0
            events.attempted = False
            events.submitted = False
            events.form_receipt = {}
            events.direct_connection = direct
            events.require_public = getattr(args, "require_public", False)
            events.screenshot = getattr(args, "screenshot", None)
            events.douyin_account = args.account if args.platform == "douyin" else ""
            events.verification_status = events.verification_phase = events.verification_screenshot = ""
            caught = None
            try:
                if argv[0] == "upload":
                    if args.platform in ('douyin','xiaohongshu') and not args.expected_user_id:
                        return 1, {"ok":False,"data":{"authentication_lost":True},"error":"上传前必须确认平台账号身份。"}
                    return asyncio.run(asyncio.wait_for(upload(args, sau_cli, events), timeout=880))
                return asyncio.run(asyncio.wait_for(account_action(argv[0], args, sau_cli),
                                                   timeout=590 if argv[0] == "login" else 85))
            except events.PrepareOnlyCompleted:
                return 0, {"ok":True,"data":{"prepared":True,"published":False,"form":events.form_receipt,"stage":events.current_stage},"error":""}
            except TimeoutError:
                if argv[0] == "upload" and not events.attempted:
                    message = "上传准备超时，尚未提交发布。请查看失败截图。"
                else:
                    message = "平台操作超时，请先核对平台作品列表。"
            except Exception as exc:
                caught = exc
                message = next((s.strip() for s in str(exc).splitlines() if s.strip()), type(exc).__name__)
                if re.search(r"cookie|token|sessionid|authorization|storage_state", message, re.I):
                    message = "平台登录状态不可用，请重新扫码。"
                message = re.sub(r"(https?://[^\s?]+)\?\S+", r"\1", message)[:250]
            if argv[0] == 'upload' and events.attempted:
                message = '已尝试点击发布一次，平台结果未确认；请核对作品记录，禁止重复上传。' + message
            data = {"form": events.form_receipt} if argv[0] == "upload" and events.form_receipt else {}
            if isinstance(caught, events.DouyinVerificationPending):
                data.update(verification_pending=True, verification=events.verification_status or "waiting", verification_phase=events.verification_phase, verification_screenshot=events.verification_screenshot)
                if events.verification_screenshot:
                    data["screenshot"] = events.verification_screenshot
            if argv[0] == "upload":
                data.update({"stage":events.current_stage,"elapsed_ms":int((__import__('time').monotonic()-events.start_time)*1000),
                             "pre_submit_errors":events.pre_submit_errors,"submit_attempted":events.attempted})
                if len(events.submit_work_ids) == 1:
                    data["work_id"] = next(iter(events.submit_work_ids))
                if not events.attempted and isinstance(caught, events.ForegroundRequired): data['foreground_required']=True
            if argv[0] == "upload" and events.account_abnormal_confirmed:
                data["account_abnormal"] = True
            if argv[0] == "upload" and not events.attempted and (publish_receipt.identity_mismatch or events.auth_invalid_confirmed):
                data["authentication_lost"] = True
            if events.screenshot and events.screenshot.is_file():
                data["screenshot"] = str(args.screenshot)
            return 1, {"ok": False, "data": data, "error": message}


def task_public_policy(args):
    """Read the claimed native task for compatibility with an already-running worker."""
    if args.platform != "douyin":
        return False
    root = os.environ.get("MIXCUT_DATA_ROOT", "").strip()
    if not root and Path('F:/codex/WHFactory/runtime/mixcut-store').is_dir():
        root = 'F:/codex/WHFactory/runtime/mixcut-store'
    if not root:
        for env in ("APPDATA", "LOCALAPPDATA"):
            pointer = Path(os.environ.get(env, "")) / "MixCut" / "data-root.txt"
            if pointer.is_file():
                root = pointer.read_text(encoding="utf-8-sig").strip()
                if root:
                    break
    if not root:
        root = str(Path(os.environ["APPDATA"]) / "MixCut")
    db = Path(root) / "mixcut.db"
    if not db.is_file():
        raise RuntimeError("无法读取发布任务数据库，尚未提交。")
    with contextlib.closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        columns = {r[1] for r in conn.execute("PRAGMA table_info(PublishTasks)")}
        if "RequirePublic" not in columns:
            return False
        rows = conn.execute("SELECT AccountId, VideoPath, VideoSha256, Title, RequirePublic FROM PublishTasks WHERE Status='publishing' AND Platform='douyin'").fetchall()
    if len(rows) != 1:
        raise RuntimeError("无法唯一核对正在执行的抖音任务，尚未提交。")
    account, path, sha, title, required = rows[0]
    digest = hashlib.sha256()
    with args.file.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1048576), b""):
            digest.update(chunk)
    if (UUID(str(account)) != UUID(args.account) or Path(path).resolve() != args.file.resolve()
            or sha.lower() != digest.hexdigest() or title != args.title):
        raise RuntimeError("账号、视频或标题与正在执行的发布任务不一致，尚未提交。")
    return bool(required)

async def upload(args, sau, events):
    adapters = {
        "douyin": (sau.DouyinVideoUploadRequest, sau.upload_video),
        "xiaohongshu": (sau.XiaohongshuVideoUploadRequest, sau.upload_xiaohongshu_video),
        "channels": (sau.TencentVideoUploadRequest, sau.upload_tencent_video),
    }
    request, invoke = adapters[args.platform]
    events.progress("account_check")
    if args.platform in ('douyin','xiaohongshu'):
        import publish_receipt
        publish_receipt.expected_identity = None
        try:
            code, checked = await account_action('check',args,sau)
        except ValueError:
            return 1, {"ok":False,"data":{"authentication_lost":True},"error":"平台身份与原绑定不一致，请重新扫码。"}
        if code != 0:
            return 1, {"ok":False,"data":{"authentication_lost":True},"error":"平台登录已失效，请重新扫码。"}
        publish_receipt.expected_identity = args.expected_user_id
    foreground = args.foreground and args.platform != 'douyin'
    events.progress("upload_start", detail="foreground_verification" if foreground else "headless")
    events.expected_work = (PLATFORMS[args.platform], args.title)
    events.expected_metadata = (args.platform, args.title, args.desc, sau.parse_tags(args.tags))
    events.declare_ai = args.ai_declaration == "on"
    events.form_receipt = {}
    events.manager_receipt = {}
    events.require_public = events.require_public or (not args.prepare_only and task_public_policy(args))
    await invoke(request(account_name=args.account, video_file=args.file.resolve(), title=args.title,
                         description=args.desc, tags=sau.parse_tags(args.tags), publish_date=0, headless=not foreground))
    if not events.submitted:
        raise RuntimeError("未取得发布确认，请人工核对平台作品列表")
    if not events.post_url and events.manager_receipt.get("status") != "found":
        raise RuntimeError("提交后的作品暂未在管理页找到，请核对该账号作品列表。")
    events.progress("link_received" if events.post_url else "work_found_without_link")
    return 0, {"ok": True, "data": {"published": True, "post_url": events.post_url,
               "form": events.form_receipt, "management": events.manager_receipt,
               "work_id": events.manager_receipt.get("work_id") or (next(iter(events.submit_work_ids)) if len(events.submit_work_ids) == 1 else None)}, "error": ""}
