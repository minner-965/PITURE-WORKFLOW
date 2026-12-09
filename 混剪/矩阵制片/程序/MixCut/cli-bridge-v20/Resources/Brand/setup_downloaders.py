"""Install pinned upstream extractors into separate local environments."""

import concurrent.futures
import io
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from store import HERE, ROOT

VENDOR = HERE.parent / "程序/对标工具"
PINS = {
    "TikTokDownloader": "207e2184e1004f4f5bf87fb69231f3bb5731adbb",
    "XHS-Downloader": "47840a1bee8438324ff10753c4291148c46071c8",
}


def install(name):
    target = VENDOR / name
    code = target / PINS[name]
    target.mkdir(parents=True, exist_ok=True)
    if not code.exists():
        url = "https://codeload.github.com/JoeanAmier/" + name + "/zip/" + PINS[name]
        with tempfile.TemporaryDirectory(dir=target) as work, urllib.request.urlopen(url, timeout=90) as res:
            with zipfile.ZipFile(io.BytesIO(res.read())) as archive:
                archive.extractall(work)
            next(Path(work).iterdir()).rename(code)
    uv = ROOT / "万物荟/WWHP/tools/VoiceStudio/resources/tools/uv.exe"
    env = target / "env"
    if not (env / "Scripts/python.exe").is_file():
        subprocess.run([uv, "venv", "--python", sys.executable, env], check=True)
    # The direct versions in requirements.txt are from this exact release.
    subprocess.run(
        [
            uv,
            "pip",
            "install",
            "--python",
            env / "Scripts/python.exe",
            "--index-url",
            "https://pypi.org/simple",
            "-r",
            code / "requirements.txt",
        ],
        check=True,
    )
    return name


if __name__ == "__main__":
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        for ready in pool.map(install, PINS):
            print(ready, "已安装")
