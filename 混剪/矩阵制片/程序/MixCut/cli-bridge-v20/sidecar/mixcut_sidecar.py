"""Versioned, single-line JSON interface used by the MixCut desktop."""
import contextlib
import hashlib
import json
import os
from pathlib import Path
import sys
import traceback

COMMIT = "0012d2c355f88f683cc38dde2a2db209e14091bc"
CLI_SHA256 = "0c45c1780865ebcb3de253c865d9a02c33a2c38d376a9ef633ac8b9ffc9e755e"
LOCK_SHA256 = "0432f18ef9555f31284cb3dcff2211d3875ec8841a7d9019fbe95623cc37c8df"
INSTALL_RELEASE = Path(__file__).absolute().parent
RELEASE = INSTALL_RELEASE.resolve()
VENDOR = RELEASE / "vendor" / "social-auto-upload"


def check_python():
    import ctypes
    if sys.version_info[:2] != (3, 12) or not Path(sys.prefix).samefile(RELEASE / "venv"):
        raise RuntimeError("需要本组件的 Python 3.12 虚拟环境")
    ctypes.WinDLL(str(RELEASE / "python" / "msvcp140.dll"))
    return sys.version.split()[0]


def check_sau():
    import tomllib
    for name, expected in (("sau_cli.py", CLI_SHA256), ("uv.lock", LOCK_SHA256)):
        if hashlib.sha256((VENDOR / name).read_bytes()).hexdigest() != expected:
            raise RuntimeError(f"{name} 与锁定版本不一致")
    if (VENDOR / "UPSTREAM").read_text(encoding="ascii").strip() != COMMIT:
        raise RuntimeError("上游版本记录不匹配")
    import cv2  # Upstream loads the QR reader lazily.
    import sau_cli
    if not callable(sau_cli.main) or not callable(cv2.QRCodeDetector):
        raise RuntimeError("发布或扫码组件未完整安装")
    if sau_cli.resolve_runtime_home() != Path(os.environ["MIXCUT_SIDECAR_STATE"]):
        raise RuntimeError("账号状态目录配置有误")
    version = tomllib.loads((VENDOR / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    return f"{version} · {COMMIT}"


def check_browser():
    from importlib.metadata import version
    from patchright.sync_api import sync_playwright
    driver = version("patchright")
    if driver != "1.58.2":
        raise RuntimeError(f"浏览器驱动版本不匹配 ({driver})")
    with sync_playwright() as automation:
        executable = Path(automation.chromium.executable_path)
        if not executable.is_file() or not executable.resolve().is_relative_to(RELEASE / "browsers"):
            raise RuntimeError("本组件的 Chromium 缺失")
        browser = automation.chromium.launch(executable_path=str(executable), headless=True, timeout=15000)
        try:
            page = browser.new_page()
            if page.evaluate("1 + 1") != 2:
                raise RuntimeError("Chromium 页面未响应")
            return f"{browser.version} · Patchright {driver}"
        finally:
            browser.close()


def env_check():
    components = {}
    for name, probe in (("python", check_python), ("sau", check_sau), ("chromium", check_browser)):
        try:
            components[name] = {"ok": True, "version": probe()}
        except Exception as exc:
            short = str(exc).splitlines()[0] or type(exc).__name__
            print(f"{name}: {short}", file=sys.stderr)
            components[name] = {"ok": False, "error": short}
    ok = all(item["ok"] for item in components.values())
    return (0 if ok else 1), {"ok": ok, "data": components, "error": "" if ok else "环境自检未通过，请安装 / 修复。"}


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    try:
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(RELEASE / "browsers")
        # Resolving the program before locating accounts can select a launcher's private cache.
        os.environ["MIXCUT_SIDECAR_STATE"] = str(INSTALL_RELEASE.parent.parent / "state")
        sys.path.insert(0, str(VENDOR))
        sys.path.insert(1, str(RELEASE))
        with contextlib.redirect_stdout(sys.stderr):
            if sys.argv[1:] == ["env-check"]:
                code, reply = env_check()
            elif sys.argv[1:2] in (["login"], ["check"], ["upload"], ["commit-login"], ["discard-login"]):
                from publishing import dispatch
                code, reply = dispatch(sys.argv[1:])
            else:
                code, reply = 1, {"ok": False, "data": {}, "error": "未知的发布组件命令"}
    except Exception as exc:
        traceback.print_exc(file=sys.stderr)
        code, reply = 2, {"ok": False, "data": {}, "error": str(exc)}
    print(json.dumps(reply, ensure_ascii=False, separators=(",", ":")), flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
