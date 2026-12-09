#!/usr/bin/env python3
"""核对仓库能否还原：找出代码引用了、仓库里却没有的文件。

用法（仓库根目录）：
    python tools/check_restore.py

检查五项：必需文件、C# 命名空间、MixCut 工程文件引用、JS 相对导入、Python 本地模块。
全部通过退出码为 0。媒体、模型、运行环境和第三方项目按约定不上传，不在检查范围内。
"""
import ast
import importlib.util
import re
import subprocess
import sys
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LINES = ("共用", "换脸", "混剪", "科普", "记忆与规则")
SKIP = {"node_modules", ".git", "__pycache__", ".venv", "site-packages"}

# 代码里直接调用、缺了就跑不起来的文件（相对仓库根目录）
REQUIRED = [
    "共用/WHFactory项目/work/wanwuhui_1125/mixcut_adapter.py",
    "共用/WHFactory项目/work/wanwuhui_1125/music_authority.py",
    "共用/WHFactory项目/work/wanwuhui_1125/factory_effects.py",
    "共用/WHFactory项目/work/wanwuhui_1125/制作规则.json",
    "共用/WHFactory项目/work/migration_factory/runtime/run.py",
    "混剪/MixCut源码/src/MixCut/Resources/AppIcon.ico",
    "混剪/MixCut源码/LICENSE",
    "记忆与规则/工作区skills/skills/wanwuhui-science-video/scripts/series.py",
]

# 需要 pip 或第三方项目提供、本来就不随仓库上传的模块
THIRD_PARTY = set("""sherpa_onnx patchright loguru prompt_toolkit tokenizers zxingcpp fontTools debugpy flash_attn
setuptools annotationlib tn sau_cli uploader source backend pytest playwright pypinyin fastjsonschema lark_oapi
numpy PIL cv2 requests yaml scipy torch torchaudio torchvision transformers librosa soundfile pydub whisper
faster_whisper demucs onnxruntime paddleocr paddle openai httpx aiohttp websocket websockets tqdm pandas
openpyxl docx bs4 lxml jieba rapidfuzz psutil pynvml win32api win32con win32gui pywintypes pythoncom win32com
winrt comtypes modelscope funasr cosyvoice huggingface_hub safetensors einops sentencepiece gradio fastapi
uvicorn pydantic jinja2 matplotlib skimage imageio av moviepy mediapipe insightface sklearn numba pyloudnorm
noisereduce webrtcvad qrcode mutagen chardet regex dateutil rich colorama tomli keyring cryptography Crypto
DrissionPage pyautogui pyperclip pywinauto uiautomation folder_paths comfy server execution nodes cn2an
diffusers accelerate peft decord typing_extensions yt_dlp edge_tts dashscope click msvcrt winreg _winapi
win32file win32event win32process opencc omegaconf hydra""".split())


def tracked():
    """只看已提交进 Git 的文件，本地没加入 Git 的副本（第三方包等）不算。没有 Git 时退回全盘扫描。"""
    try:
        out = subprocess.run(["git", "-c", "core.quotepath=off", "ls-files", "-z", "--", *LINES],
                             cwd=ROOT, capture_output=True, check=True).stdout
        return [ROOT / name for name in out.decode("utf-8").split("\0") if name]
    except (OSError, subprocess.CalledProcessError):
        return [path for line in LINES for path in (ROOT / line).rglob("*") if path.is_file()]


_TRACKED = None


def files(suffixes):
    global _TRACKED
    if _TRACKED is None:
        _TRACKED = tracked()
    for path in _TRACKED:
        if path.suffix in suffixes and not SKIP.intersection(path.parts) and path.is_file():
            yield path


def rel(path):
    return path.relative_to(ROOT).as_posix()


def check_required():
    return [f"缺少 {item}" for item in REQUIRED if not (ROOT / item).exists()]


# MixCut 里用到、必须有文件声明的类型（上次上传漏掉过）
REQUIRED_TYPES = ["WindowsFeishuCredential", "FeishuSecretStore"]


def check_csharp():
    used, declared, types = {}, set(), set()
    for path in files({".cs"}):
        text = path.read_text(encoding="utf-8-sig", errors="ignore")
        declared.update(re.findall(r"^\s*namespace\s+(MixCut[\w.]*)", text, re.M))
        types.update(re.findall(r"\b(?:class|record|struct|interface|enum)\s+(\w+)", text))
        for name in re.findall(r"^using\s+(MixCut[\w.]*)\s*;", text, re.M):
            used.setdefault(name, path)
    problems = [f"命名空间 {name} 没有任何文件声明（例如 {rel(path)} 在用）"
                for name, path in sorted(used.items()) if name not in declared]
    problems += [f"类型 {name} 没有任何文件声明，MixCut 编译会失败" for name in REQUIRED_TYPES if name not in types]
    return problems


def check_csproj():
    problems = []
    for project in files({".csproj"}):
        text = project.read_text(encoding="utf-8-sig")
        for include in re.findall(r'<(?:Resource|Content|None|EmbeddedResource)\s+Include="([^"]+)"', text):
            for item in include.split(";"):
                # 带变量的路径和构建产物（bin、dist）不查
                if "$(" in item or "*" in item or "?" in item:
                    continue
                if not (project.parent / item.replace("\\", "/")).exists():
                    problems.append(f"{rel(project)} 引用的 {item} 不存在")
        for icon in re.findall(r"<ApplicationIcon>([^<]+)</ApplicationIcon>", text):
            if not (project.parent / icon.replace("\\", "/")).exists():
                problems.append(f"{rel(project)} 的程序图标 {icon} 不存在，编译会失败")
    return sorted(set(problems))


def check_javascript():
    # (?<!\\n)：跳过写在字符串里的代码（测试里生成的假脚本）
    pattern = re.compile(r"""(?<!\\n)(?:from\s+|require\(\s*|import\(\s*)['"](\.{1,2}/[^'"]+)['"]""")
    problems = []
    for path in files({".mjs", ".cjs", ".js", ".ts", ".tsx"}):
        for target in pattern.findall(path.read_text(encoding="utf-8", errors="ignore")):
            # node_modules 里的包按约定不上传；?scene、?project 是构建工具的查询参数，不属于文件名
            if "node_modules" in target:
                continue
            base = path.parent / target.split("?")[0]
            candidates = [base] + [base.with_name(base.name + ext) for ext in (".js", ".mjs", ".cjs", ".ts", ".tsx", ".json")]
            candidates += [base / ("index" + ext) for ext in (".js", ".mjs", ".ts", ".tsx")]
            if not any(candidate.exists() for candidate in candidates):
                problems.append(f"{rel(path)} 导入的 {target} 不存在")
    return problems


def check_python():
    local = set()
    sources = list(files({".py"}))
    for path in sources:
        local.add(path.stem)
        local.update(part for part in path.relative_to(ROOT).parts[:-1])
    missing = {}
    for path in sources:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", SyntaxWarning)
                tree = ast.parse(path.read_bytes())
        except SyntaxError:
            missing.setdefault("(语法错误)", rel(path))
            continue
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name.split(".")[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module.split(".")[0]]
            for name in names:
                if (name in sys.stdlib_module_names or name in local or name in THIRD_PARTY
                        or name.startswith("_") or importlib.util.find_spec(name) is not None):
                    continue
                missing.setdefault(name, rel(path))
    return [f"模块 {name} 在仓库里找不到（例如 {path} 在用）" for name, path in sorted(missing.items())]


def main():
    checks = [("必需文件", check_required), ("C# 命名空间", check_csharp), ("MixCut 工程引用", check_csproj),
              ("JS 相对导入", check_javascript), ("Python 本地模块", check_python)]
    failed = 0
    for title, check in checks:
        problems = check()
        print(f"{'通过' if not problems else '未通过'}  {title}" + (f"：{len(problems)} 处" if problems else ""))
        for problem in problems[:15]:
            print("    " + problem)
        if len(problems) > 15:
            print(f"    …另有 {len(problems) - 15} 处")
        failed += bool(problems)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
