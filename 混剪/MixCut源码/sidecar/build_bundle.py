"""Build the offline Windows payload with the upstream uv lock and browser installer."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from zipfile import ZipFile, ZIP_DEFLATED

COMMIT = "0012d2c355f88f683cc38dde2a2db209e14091bc"
SOURCE_SHA256 = "c647bfd86be8e9c35bd50dafd92b1a1e150a148891b5f856f3505ebe7fe6615c"
SIDE = Path(__file__).resolve().parent


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def copy_python(target):
    source = Path(sys.base_prefix)
    ignore = shutil.ignore_patterns("site-packages", "__pycache__", "*.pyc", "idlelib", "tkinter", "test", "tests")
    for name in ("Lib", "DLLs"):
        shutil.copytree(source / name, target / name, ignore=ignore)
    for name in ("python.exe", "pythonw.exe", "python3.dll", "python312.dll",
                 "vcruntime140.dll", "vcruntime140_1.dll", "LICENSE.txt"):
        shutil.copy2(source / name, target / name)


def build(args, work):
    archive = args.source_zip or work / "upstream.zip"
    if not args.source_zip:
        urllib.request.urlretrieve(f"https://codeload.github.com/dreammis/social-auto-upload/zip/{COMMIT}", archive)
    if sha256(archive) != SOURCE_SHA256:
        raise ValueError("Upstream source archive checksum mismatch")
    with ZipFile(archive) as upstream:
        upstream.extractall(work / "source")
    source = work / "source" / f"social-auto-upload-{COMMIT}"
    payload = work / "payload"
    vendor = payload / "vendor" / "social-auto-upload"
    vendor.mkdir(parents=True)
    for name in ("uploader", "utils", "myUtils"):
        shutil.copytree(source / name, vendor / name)
    for name in ("sau_cli.py", "uv.lock", "pyproject.toml", "conf.example.py", "LICENSE"):
        shutil.copy2(source / name, vendor / name)
    (vendor / "UPSTREAM").write_text(COMMIT + "\n", encoding="ascii")

    runtime = payload / "python"
    runtime.mkdir()
    copy_python(runtime)
    req = work / "requirements.txt"
    subprocess.run([args.uv, "export", "--frozen", "--no-dev", "--no-emit-project", "--no-header",
                    "--format", "requirements.txt", "--output-file", req, "--quiet"], cwd=source, check=True)
    # sau_cli imports several platform modules at startup. The pinned upstream's
    # requirements.txt includes Playwright, but its pyproject/uv.lock omits it.
    legacy = (source / "requirements.txt").read_bytes()
    encoding = "utf-16" if legacy.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    if "playwright==1.52.0" not in legacy.decode(encoding).splitlines():
        raise ValueError("Review the Playwright pin against the upstream CLI")
    with req.open("a", encoding="utf-8") as stream:
        stream.write("\nplaywright==1.52.0 --hash=sha256:dcbf75101eba3066b7521c6519de58721ea44379eb17a0dafa94f9f1b17f59e4\n")
    shutil.copy2(req, SIDE / "requirements.txt")
    packages = payload / "venv" / "Lib" / "site-packages"
    subprocess.run([args.uv, "pip", "install", "--python", sys.executable, "--target", packages,
                    "--require-hashes", "--only-binary", ":all:", "--requirements", req], check=True)
    env = {**os.environ, "PYTHONPATH": str(packages), "PYTHONNOUSERSITE": "1",
           "PLAYWRIGHT_BROWSERS_PATH": str(payload / "browsers")}
    subprocess.run([str(runtime / "python.exe"), "-s", "-m", "patchright", "install", "chromium"],
                   env=env, check=True)
    links = payload / "browsers" / ".links"
    if links.exists():
        for link in links.iterdir():
            if link.is_file():
                link.unlink()
        links.rmdir()
    output = SIDE / "dist"
    output.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=output, suffix=".tmp", delete=False) as handle:
        fresh = Path(handle.name)
    try:
        with ZipFile(fresh, "w", compression=ZIP_DEFLATED, compresslevel=5) as bundle:
            for file in sorted(payload.rglob("*")):
                if file.is_file() and "__pycache__" not in file.parts and file.suffix != ".pyc":
                    bundle.write(file, file.relative_to(payload))
        digest = sha256(fresh)
        fresh.replace(output / "runtime.zip")
        (output / "runtime.sha256").write_text(digest + "\n", encoding="ascii")
        print(json.dumps({"sha256": digest, "bytes": (output / "runtime.zip").stat().st_size}))
    finally:
        fresh.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--uv", default="uv")
    parser.add_argument("--source-zip", type=Path)
    args = parser.parse_args()
    if sys.platform != "win32" or sys.version_info[:2] != (3, 12) or sys.maxsize < 2**32:
        parser.error("Run with a standard Windows x64 CPython 3.12 distribution")
    with tempfile.TemporaryDirectory(prefix="mixcut-sidecar-build-") as workdir:
        build(args, Path(workdir))
