"""Apply the desktop integration to the pinned upstream source at install time."""
import ast
import os
import re
from pathlib import Path
import shutil
import tomllib


def patch_video(vendor, platform, class_name):
    file = vendor / "uploader" / (platform + "_uploader") / "main.py"
    source = file.read_text(encoding="utf-8-sig")
    marker = "from publish_events import record_page, manual_sms, ManualVerificationTimeout, submit_once"
    if marker in source:
        if platform == "douyin" and "from douyin_profile import douyin_context" not in source:
            source = patch_douyin_profile(source)
            compile(source, str(file), "exec")
            file.write_text(source, encoding="utf-8")
        return
    lines = source.splitlines(keepends=True)
    cls = next(c for c in ast.parse(source).body if isinstance(c, ast.ClassDef) and c.name == class_name)
    method = next(m for m in cls.body if getattr(m, "name", "") == "upload")
    block = lines[method.lineno - 1:method.end_lineno]
    page = next(i for i, line in enumerate(block) if line.strip() == "page = await context.new_page()")
    indentation = block[page][:len(block[page]) - len(block[page].lstrip())]
    end = next(i for i in range(page + 1, len(block)) if block[i].strip() in ("finally:", "await context.close()"))
    block[page + 1:end] = [indentation + "async with record_page(page):\n"] + ["    " + l if l.strip() else l for l in block[page + 1:end]]
    imports = marker + (", douyin_network_args, dismiss_topic_suggestions, PreSubmitFailure, PrepareOnlyCompleted, pre_submit_error, progress" if platform == "douyin" else "")
    block.insert(1, "        " + imports + "\n")
    lines[method.lineno - 1:method.end_lineno] = block
    source = "".join(lines)
    # All replacements are limited to the first (video) occurrence in the verified pin.
    if platform == "douyin":
        launch = 'headless=self.headless, channel="chromium", args=['
        source = replace_once(source, launch, launch + '*douyin_network_args(), ')
        check_launch = 'launch_kwargs = {"headless": use_headless, "channel": "chromium", "args": ['
        source = replace_once(source, check_launch, check_launch + '*douyin_network_args(), ')
        # With any init script registered, Patchright rewrites each HTML response's CSP and appends
        # `script-src ... *` when the page has none. Douyin's enforced policy has no script-src, so
        # worker-src falls back to the injected one, `*` excludes blob:, and the uploader SDK's blob
        # Worker is refused: only small requests go out and the card shows 上传失败. Patchright is the
        # stealth layer, so the video upload context runs without the extra stealth script.
        stealth = "        context = await set_init_script(context)\n"
        index = source.index(stealth, source.index(marker))
        source = source[:index] + source[index + len(stealth):]
        nav = '\n            await page.goto("https://creator.douyin.com/creator-micro/content/upload",'
        opening = source.index(nav, source.index("async with record_page(page):"))
        source = source[:opening] + "\n            progress('open_upload_page')" + source[opening:]
        # The pinned loop treats a retry button as success and silently retries failed transfers.
        # Watch the video card before continuing with the upstream metadata and submission steps.
        check = source.index("number = await page.locator(", source.index("async with record_page(page)"))
        start = source.rindex("            while True:\n", 0, check)
        end = source.index("            if self.productLink and self.productTitle:", check)
        source = source[:start] + "            from publish_events import wait_for_douyin_upload\n            await wait_for_douyin_upload(page)\n\n" + source[end:]
        start = source.index("douyin_logger.warning(", source.index("if await sms_input.count()", source.index("async with record_page(page)")))
        end = source.index("# ── 正常发布流程", start)
        indentation = source[source.rfind("\n",0,end)+1:end]
        source = source[:start] + "await manual_sms(sms_input)\n\n" + indentation + source[end:]
        source = replace_once(source, "await publish_button.click(force=True)", "await submit_once(publish_button)")
        source = replace_once(source, "await wait_for_douyin_upload(page)", "await wait_for_douyin_upload(page)\n            progress('upload_complete')")
        overlay_start = source.index("                # 移除会拦截发布按钮点击的新手引导/话题下拉浮层", source.index("async with record_page(page)"))
        overlay_end = source.index("                # 检测并处理短信验证码弹窗", overlay_start)
        source = source[:overlay_start] + "                await dismiss_topic_suggestions(page)\n" + source[overlay_end:]
        pattern = "except Exception:\n                    await self.handle_auto_video_cover(page)"
        replacement = ("except (ManualVerificationTimeout, PreSubmitFailure, PrepareOnlyCompleted):\n                    raise\n"
                       "                except Exception as error:\n                    pre_submit_error(error)\n"
                       "                    await self.handle_auto_video_cover(page)")
        source = replace_once(source, pattern, replacement)
        # The pinned collection helper also removes mention-wrapper; replace the entire
        # helper, including portal deletion, with a non-destructive dropdown dismissal.
        tree=ast.parse(source)
        video_cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name==class_name)
        helper=next(n for n in video_cls.body if isinstance(n,ast.AsyncFunctionDef) and n.name=='_clear_blocking_overlays')
        parts=source.splitlines(keepends=True)
        parts[helper.lineno-1:helper.end_lineno]=['    async def _clear_blocking_overlays(self, page):\n',
                                                  '        await dismiss_topic_suggestions(page)\n']
        source=''.join(parts)
        split=source.index('class DouYinNote(')
        before,after=source[:split],source[split:]
        before=before.replace('await page.keyboard.press("Escape")','await dismiss_topic_suggestions(page)')
        cover_cleanup = ('        await page.evaluate(\n'
                         '            "() => document.querySelectorAll(\'.shepherd-element,.shepherd-modal-overlay-container\').forEach(e=>e.remove())"\n'
                         '        )')
        before=replace_once(before, cover_cleanup, '        await dismiss_topic_suggestions(page)')
        before=before.replace('class DouYinBaseUploader(', 'from publish_events import dismiss_topic_suggestions\n\nclass DouYinBaseUploader(',1)
        source=before+after
    elif platform == "xiaohongshu":
        select_file = ('        await page.wait_for_url(publish_url)\n'
                       '        await page.locator("div[class^=\'upload-content\'] input[class=\'upload-input\']").set_input_files(self.file_path)')
        source = replace_once(source, select_file,
                              "        from publish_events import wait_for_xhs_form\n"
                              "        upload_input = await wait_for_xhs_form(page, publish_url)\n"
                              "        await upload_input.set_input_files(self.file_path)")
        index = source.index('await page.locator(\'button:has-text("定时发布")\').click()')
        source = source[:index] + source[index:].replace("await page.locator(", "await submit_once(page.locator(", 1).replace("').click()", "'))", 1)
        source = replace_once(source, """await page.locator('button:has-text("发布")').click()""", """await submit_once(page.locator('button:has-text("发布")'))""")
        source = replace_once(source, "    async def upload_video_content(self, page: Page) -> None:\n",
                              "    async def upload_video_content(self, page: Page) -> None:\n        from publish_events import submit_once, PreSubmitFailure, PrepareOnlyCompleted, pre_submit_error\n")
        pattern = 'except Exception:\n                xiaohongshu_logger.info(_msg("🏃", "小人正在冲刺发布视频"))'
        replacement = ('except (PreSubmitFailure, PrepareOnlyCompleted):\n                raise\n'
                       '            except Exception as error:\n                pre_submit_error(error)\n'
                       '                xiaohongshu_logger.info(_msg("🏃", "小人正在冲刺发布视频"))')
        source = replace_once(source, pattern, replacement)
        split=source.index('class XiaoHongShuNote(')
        before,after=source[:split],source[split:]
        before=before.replace('await page.keyboard.press("Escape")','await dismiss_topic_suggestions(page)')
        before=before.replace('class XiaoHongShuBaseUploader(', 'from publish_events import dismiss_topic_suggestions\n\nclass XiaoHongShuBaseUploader(',1)
        source=before+after
    else:
        start = source.index("                    try:\n                        await publish_btn.click(timeout=4000)")
        end = source.index("                if is_draft:", start)
        source = source[:start] + "                    from publish_events import submit_once\n                    await submit_once(publish_btn)\n" + source[end:]
    source = patch_account_check(source, platform)
    if platform == "douyin":
        source = patch_douyin_profile(source)
    compile(source, str(file), "exec")
    file.write_text(source, encoding="utf-8")


def patch_douyin_profile(source):
    nodes = ast.parse(source).body
    checker = next(n for n in nodes if getattr(n, "name", "") == "cookie_auth")
    video = next(n for n in nodes if getattr(n, "name", "") == "DouYinVideo")
    uploader = next(n for n in video.body if getattr(n, "name", "") == "upload")
    lines = source.splitlines(keepends=True)
    body = "".join(lines[uploader.lineno - 1:uploader.end_lineno])
    start = body.index("        browser = await playwright.chromium.launch(")
    begin = body.index("        page = await context.new_page()", start)
    end = body.rindex("        await context.close()")
    work = body[begin:end]
    validation = """            await page.wait_for_url("https://creator.douyin.com/creator-micro/content/upload", timeout=90000)"""
    work = replace_once(work, validation, """            await douyin_verification(page, '上传')\n""" + validation)
    file_wait = '            await upload_input.wait_for(state="attached", timeout=60000)'
    work = replace_once(work, file_wait, '            await douyin_verification(page, "上传")\n'
                        '            await douyin_step(page, "上传", upload_input.wait_for(state="attached", timeout=60000))')
    loop_start = work.index("            while True:")
    loop_end = work.index("            douyin_logger.info", work.index("            await asyncio.sleep(1)", loop_start))
    work = (work[:loop_start] +
            '            await douyin_step(page, "上传", page.wait_for_url('
            're.compile(r"/creator-micro/content/(publish|post/video)"), timeout=90000))\n'
            + work[loop_end:])
    for operation in (
        "self.fill_title_and_description(page, self.title, self.desc, self.tags)",
        "self.apply_self_declaration(page)",
        "self.apply_collection(page)",
        "self.set_thumbnail(page)",
    ):
        work = replace_once(work, "await " + operation, 'await douyin_step(page, "填写", ' + operation + ')')
    work = replace_once(work, "await dismiss_topic_suggestions(page)", 'await douyin_verification(page, "发布")\n'
                        '                    await dismiss_topic_suggestions(page)')
    manager_wait = ('await page.wait_for_url(\n'
                    '                        "https://creator.douyin.com/creator-micro/content/manage**",\n'
                    '                        timeout=3000,\n'
                    '                    )')
    work = replace_once(work, manager_wait, 'await douyin_step(page, "发布", ' + manager_wait.removeprefix("await ") + ')')
    work = replace_once(work, "            await context.storage_state(path=self.account_file)\n"
                        '            douyin_logger.success(_msg("🥳", "cookie 更新完毕"))\n', "")
    body = (body[:start] + '        import re\n'
            '        from douyin_profile import douyin_context\n'
            '        from publish_events import douyin_verification, douyin_step\n'
            '        args = [*douyin_network_args(), "--no-sandbox", "--disable-blink-features=AutomationControlled"]\n'
            '        async with douyin_context(playwright, self.account_file, args=args, permissions=["geolocation"]) as context:\n'
            + "".join("    " + line if line.strip() else line for line in work.splitlines(keepends=True)))
    lines[uploader.lineno - 1:uploader.end_lineno] = [body]
    lines[checker.lineno - 1:checker.end_lineno] = ['''async def cookie_auth(account_file):
    from douyin_profile import douyin_context
    from publish_events import auth_invalid, douyin_network_args, douyin_step, douyin_verification
    from publish_receipt import inspect_checked_account
    if not os.path.exists(account_file):
        return await auth_invalid(None)
    args = [*douyin_network_args(), "--no-sandbox", "--disable-blink-features=AutomationControlled"]
    async with async_playwright() as playwright:
        async with douyin_context(playwright, account_file, args=args) as context:
            page = await context.new_page()
            await douyin_step(page, '登录检查', page.goto(
                "https://creator.douyin.com/creator-micro/content/upload", wait_until="domcontentloaded", timeout=60000))
            await page.wait_for_timeout(2500)
            await douyin_verification(page, '登录检查')
            has_login = await page.get_by_text("手机号登录").count() or await page.get_by_text("扫码登录").count()
            if "content/upload" in page.url and not has_login:
                await douyin_step(page, '登录检查', inspect_checked_account(page, "douyin"))
                return True
            return await auth_invalid(page)
''']
    return "".join(lines)


def replace_once(source, before, after):
    if before not in source:
        raise ValueError("Pinned uploader hook not found: " + before.strip()[:60])
    return source.replace(before, after, 1)


def patch_account_check(source, platform):
    nodes = ast.parse(source).body
    lines = source.splitlines(keepends=True)
    check = next(n for n in nodes if getattr(n, "name", "") == "cookie_auth")
    offsets = {n.lineno for handler in ast.walk(check) if isinstance(handler, ast.ExceptHandler)
               for n in ast.walk(handler) if isinstance(n, ast.Return)}
    replacements = {}
    for stmt in ast.walk(check):
        if isinstance(stmt, ast.Return) and isinstance(stmt.value, ast.Constant) and stmt.value.value is False:
            indent = " " * stmt.col_offset
            probe = 'await auth_invalid(locals().get("page"))'
            replacements[stmt.lineno] = (indent + probe + '\n' + indent + 'raise RuntimeError("暂时无法检查平台登录状态")\n'
                                         if stmt.lineno in offsets else indent + 'return ' + probe + '\n')
        if platform == "douyin" and isinstance(stmt, ast.Pass):
            indent = " " * stmt.col_offset
            replacements[stmt.lineno] = (indent + 'if _attempt == 2:\n' + indent + '    await auth_invalid(locals().get("page"))\n'
                                         + indent + '    raise RuntimeError("暂时无法检查平台登录状态")\n')
    for number, text in replacements.items():
        lines[number - 1] = text
    positive = next(n for n in ast.walk(check) if isinstance(n, ast.Return) and isinstance(n.value, ast.Constant) and n.value.value is True)
    lines[positive.lineno - 1] = (' ' * positive.col_offset + f'await inspect_checked_account(page, "{platform}")\n'
                                  + lines[positive.lineno - 1])
    if platform == "douyin":
        lines[positive.lineno - 1] += ' ' * (positive.col_offset - 4) + 'if _attempt == 2:\n' + ' ' * positive.col_offset + 'await auth_invalid(page)\n'
    imports = "auth_invalid, douyin_network_args" if platform == "douyin" else "auth_invalid"
    lines[check.lineno - 1] += f"    from publish_events import {imports}\n"
    lines[check.lineno - 1] += "    from publish_receipt import inspect_checked_account\n"
    # Preserve the upstream QR reader and polling behaviour for the full desktop login window.
    login = next(n for n in nodes if getattr(n, "name", "") == platform + "_cookie_gen")
    defaults = dict(zip([a.arg for a in login.args.args][-len(login.args.defaults):], login.args.defaults))
    count = 600 // ast.literal_eval(defaults["poll_interval"])
    for i in range(login.lineno - 1, login.body[0].lineno - 1):
        lines[i] = re.sub(r"(\bmax_checks\s*:\s*int\s*=\s*)\d+", lambda m: m[1] + str(count), lines[i])
    if platform == "xiaohongshu":
        # Keep the pinned browser, account store and error handling. Verify at the account's
        # note manager, since the upload route can redirect to a separate security challenge.
        checker = "".join(lines[check.lineno - 1:check.end_lineno])
        start = checker.index("            await page.goto(")
        finish = checker.index("            await inspect_checked_account(", start)
        checker = (checker[:start] + "            from publish_receipt import xhs_account_ready\n"
                   + "            if not await xhs_account_ready(page):\n"
                   + "                return await auth_invalid(page)\n" + checker[finish:])
        lines[check.lineno - 1:check.end_lineno] = [checker]
    return "".join(lines)


def configure(release):
    # greenlet imports MSVCP140.dll by its original name. The locked NumPy wheel
    # already ships the same Microsoft runtime with a wheel-specific filename.
    wheel_libraries = release / "venv" / "Lib" / "site-packages" / "numpy.libs"
    cpp_runtime, = wheel_libraries.glob("msvcp140-*.dll")
    shutil.copy2(cpp_runtime, release / "python" / "msvcp140.dll")
    vendor = release / "vendor" / "social-auto-upload"
    for name, cls in (("douyin", "DouYinVideo"), ("xiaohongshu", "XiaoHongShuVideo"), ("tencent", "TencentVideo")):
        patch_video(vendor, name, cls)
    shutil.copyfile(release / "sau_conf.py", vendor / "conf.py")
    state = Path(os.environ["MIXCUT_SIDECAR_STATE"])
    (state / "cookies").mkdir(parents=True, exist_ok=True)
    # Upstream resolves package data relative to its writable BASE_DIR.
    metadata = tomllib.loads((vendor / "pyproject.toml").read_text(encoding="utf-8"))
    for package, patterns in metadata["tool"]["setuptools"]["package-data"].items():
        destination = state / package
        destination.mkdir(parents=True, exist_ok=True)
        for pattern in patterns:
            for asset in (vendor / package).glob(pattern):
                shutil.copyfile(asset, destination / asset.name)


if __name__ == "__main__":
    configure(Path(__file__).resolve().parent)
