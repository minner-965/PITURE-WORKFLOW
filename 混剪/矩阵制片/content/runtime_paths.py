"""Portable paths shared by the content runtime; never stores credentials."""
import json, os
from pathlib import Path

KEYS = ("workspace", "media_library", "archive", "models", "data_root", "studio_python", "paddle_ocr", "fonts", "ffmpeg", "ffprobe", "voice_registry", "voice_root", "cosyvoice_cli", "bgm", "output")
FILE_KEYS = ("studio_python", "ffmpeg", "ffprobe", "voice_registry", "cosyvoice_cli")

def settings_file():
    return Path(os.environ.get("MIXCUT_PATHS_FILE") or Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "MixCut" / "paths.json").expanduser()

def settings():
    path = settings_file()
    if not path.exists(): return {}
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or any(k not in KEYS or not isinstance(v, str) for k,v in data.items()):
        raise ValueError("Invalid MixCut paths configuration")
    return data

def path(key):
    env = {"workspace":"MIXCUT_MATRIX_WORKSPACE", "media_library":"MIXCUT_MEDIA_LIBRARY", "archive":"MIXCUT_CONTENT_ORIGINAL_ARCHIVE", "data_root":"MIXCUT_DATA_ROOT"}.get(key)
    value = (os.environ.get(env, "").strip() if env else "") or settings().get(key, "").strip()
    defaults = {"workspace": Path.home()/"MixCut"/"workspace", "media_library": Path.home()/"MixCut"/"media", "archive": Path.home()/"MixCut"/"archive", "models": Path.home()/"MixCut"/"models", "data_root": Path(os.environ.get("APPDATA") or Path.home())/"MixCut"}
    workspace = path("workspace") if key not in defaults else None
    media = path("media_library") if key == "bgm" else None
    if workspace is not None:
        packaged = Path(__file__).resolve().parents[2] / "bin"
        binaries = Path(os.environ["MIXCUT_CONTENT_BIN"]) if os.environ.get("MIXCUT_CONTENT_BIN") else (
            packaged if (packaged/"ffmpeg.exe").is_file() else workspace/"矩阵制片/程序/MixCut/bin")
        defaults.update({"studio_python": workspace/"万物荟/WWHP/tools/studio-python/python.exe", "paddle_ocr": workspace/"PaddleOCR-thirdparty",
                         "fonts": workspace/"WHFactory/runtime/fonts", "ffmpeg": binaries/"ffmpeg.exe", "ffprobe": binaries/"ffprobe.exe",
                         "voice_registry": workspace/"万物荟/WWHP/voices/音色登记.json", "voice_root": workspace/"万物荟/WWHP",
                         "bgm": media/"配乐/bgm" if media else workspace})
        if key == "output":
            defaults[key] = (workspace/"矩阵制片/内容生产数据" if (workspace/"矩阵制片/content/studio.py").is_file()
                             else path("data_root")/"内容生产数据")/"整篇成片"
        if key == "cosyvoice_cli": defaults[key] = path("voice_root")/"tools/q8/runtime/cosyvoice-cli.exe"
    return Path(value or defaults[key]).expanduser().resolve()

def list_paths():
    return {"settings_file":str(settings_file()), "paths":{k:str(path(k)) for k in KEYS}}

def set_path(key, value):
    if key not in KEYS: raise ValueError("Unknown path key")
    if not value or not Path(value).is_absolute(): raise ValueError("Path must be absolute")
    data=settings(); data[key]=str(Path(value).resolve()); target=settings_file(); target.parent.mkdir(parents=True, exist_ok=True)
    temp=target.with_suffix(".tmp"); temp.write_text(json.dumps(data, ensure_ascii=False, indent=2),encoding="utf-8"); temp.replace(target)
    return list_paths()

def check_paths():
    result=list_paths(); result["exists"]={k:(Path(v).is_file() if k in FILE_KEYS else Path(v).is_dir()) for k,v in result["paths"].items()}; return result
