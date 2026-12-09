"""Keyword search on Douyin, then download the chosen results with MixCut's stage-07 fetch().
usage: keyword_fetch.py search KEYWORD [KEYWORD...]      -> prints candidates (no download)
       keyword_fetch.py fetch ITEM_ID [ITEM_ID...]       -> downloads via fetch()"""
import json, os, subprocess, sys
from pathlib import Path

workspace = Path(os.environ.get('MIXCUT_MATRIX_WORKSPACE') or __import__('runtime_paths').path('workspace'))
content = workspace / '矩阵制片/content'
if not (content / 'downloads.py').is_file(): content = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(content))
sys.stdout.reconfigure(encoding="utf-8")
from downloads import profile, fetch, VENDOR, PINS, ROOT
from store import connect, settings

HERE = Path(__file__).parent
TOOL = VENDOR / "TikTokDownloader"


def search(keyword, cookie, include_search_nil=False, pages=1):
    node = ROOT / "WechatVideo/_kit/runtime/node/bin"
    r = subprocess.run([TOOL / "env/Scripts/python.exe", "-B", "-X", "utf8", HERE / "search_douyin.py"],
                       cwd=TOOL / PINS["TikTokDownloader"],
                       input=json.dumps({"keyword": keyword, "cookie": cookie, "pages": pages, "include_search_nil": include_search_nil}).encode(),
                       capture_output=True, timeout=180 if pages <= 5 else 1800,  # all pages: paced by upstream, can take a while
                       env=dict(os.environ, PATH=str(node) + os.pathsep + os.environ["PATH"], PYTHONIOENCODING="utf-8"))
    lines = r.stdout.decode("utf-8", "replace").strip().splitlines()
    if r.returncode or not lines:
        return {"error": "抖音搜索组件未返回结果"}
    try: return json.loads(lines[-1])
    except (ValueError, TypeError): return {"error": "抖音搜索组件返回格式无效"}


if __name__ == "__main__":
    mode, args = sys.argv[1], sys.argv[2:]
    if mode == "search":
        cookie = profile("read", "抖音")
        out = {}
        for kw in args:
            out[kw] = search(kw, cookie)
        print(json.dumps(out, ensure_ascii=False))
    else:
        db = connect()
        try:
            text = "\n".join(f"https://www.douyin.com/video/{i}" for i in args)
            res = fetch(db, text, settings(db), None)
            print(json.dumps(res, ensure_ascii=False))
        finally:
            db.close()
