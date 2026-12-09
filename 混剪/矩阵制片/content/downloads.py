"""Share text -> vetted platform item -> reference-only inbox + metadata."""

from datetime import datetime, timedelta, timezone
import http.client
import json
import os
from pathlib import Path
import random
import re
import shutil
import subprocess
import tempfile
import time
import urllib.parse
import urllib.request
from benchmarks import import_video, probe
from extract_link import douyin_item
from model import progress
from setup_downloaders import PINS, VENDOR
from store import DATA, HERE, ROOT, atomic, dump, sha

SHANGHAI = timezone(timedelta(hours=8))
AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/133.0.0.0 Safari/537.36"
PLATFORMS = {
    "抖音": ("douyin.com", "iesdouyin.com"),
    "小红书": ("xiaohongshu.com", "xhslink.com", "xhslink.cn", "rednote.com"),
}


def public_food_sources():
    return json.loads((HERE / "public_food_sources.json").read_text("utf-8-sig"))


def platform(url):
    p = urllib.parse.urlsplit(url)
    host = (p.hostname or "").lower()
    if p.scheme not in ("http", "https") or p.username or p.password or p.port not in (None, 80, 443):
        return None
    if any(row["url"] == url for row in public_food_sources()):
        return "食品工厂公开实拍"
    return next(
        (
            label
            for label, domains in PLATFORMS.items()
            for d in domains
            if host == d or host.endswith("." + d)
        ),
        None,
    )


def urls(text):
    text = re.sub(r"(https?)\\:", r"\1:", text, flags=re.I)
    return [
        s.rstrip(".,!?:;)]}")
        for s in re.findall(r"""https?://[^\s<>"'，。；、！《》【】（）\u4e00-\u9fff]+""", text, re.I)
    ]


def item_id(url, service):
    if service == "食品工厂公开实拍":
        return next(row["item_id"] for row in public_food_sources() if row["url"] == url)
    pattern = (
        r"/(?:video|note|share/video)/(\d+)"
        if service == "抖音"
        else r"/(?:explore|search_result|discovery/item|user/profile/[^/]+)/([0-9a-f]{15,32})"
    )
    m = re.search(pattern + r"(?:/|$)", urllib.parse.urlsplit(url).path, re.I)
    if m:
        return m.group(1)
    if service == "抖音":
        params = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        for name in ("modal_id", "aweme_id", "item_id"):
            for value in params.get(name, []):
                if re.fullmatch(r"[0-9]{5,22}", value):
                    return value
    return ""


def browser_tool(action, service, url="", key=""):
    if service not in PLATFORMS:
        raise ValueError("请选择抖音或小红书")
    folder = DATA / "download-profiles" / service
    res = subprocess.run(
        [
            ROOT / "WechatVideo/_kit/runtime/node/bin/node.exe",
            HERE / "download_profile.cjs",
            action,
            service,
            folder,
            url,
            key,
        ],
        capture_output=True,
        timeout=350 if action == "login" else 75,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if res.returncode:
        raise ValueError("下载专用浏览器未完成操作，请关闭同一平台的专用窗口后重试")
    return res.stdout.decode("utf-8") if action == "login" else json.loads(res.stdout)


def cookies_header(cookies):
    return "; ".join(f"{x['name']}={x['value']}" for x in cookies)


def profile(action, service):
    if service == "抖音":
        if action == "read":
            from fixed_douyin import call
            return cookies_header(call('cookies'))
        raise ValueError("抖音素材复用 MixCut 发布账号，请在「发布账号」登录。")
    if action == "read" and not (DATA / "download-profiles" / service).is_dir():
        return ""
    result = browser_tool(action, service)
    return cookies_header(result) if action == "read" else result


class PlatformRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if platform(newurl) != platform(req.full_url):
            raise ValueError("分享地址跳转到了其他平台")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class ImageNote(ValueError):
    def __init__(self, key, images):
        super().__init__(f"这条小红书笔记是图文（{images} 张图片），没有视频可导入")
        self.key = key
        self.images = images


def upstream(service, url, key):
    if service == "食品工厂公开实拍":
        source = next(row for row in public_food_sources() if row["url"] == url)
        return dict(item_id=key, author=source["author"], title=source["title"], source_page=source["page"],
                    media=[source["url"]], media_referer=source["page"])
    package = "TikTokDownloader" if service == "抖音" else "XHS-Downloader"
    vendor = VENDOR / package
    py = vendor / "env/Scripts/python.exe"
    if not py.exists():
        raise ValueError("下载组件未安装，请运行 content/setup_downloaders.py")
    note = None
    if service == "小红书":
        access = browser_tool("note-access", service, url)
        if access.get("login_required"):
            raise ValueError("小红书将笔记转到登录页，请点击「小红书下载专用账号登录」，登录后重新获取")
        if not access.get("url") or platform(access["url"]) != service:
            raise ValueError("未能打开小红书笔记页，请检查分享链接")
        url, cookie = access["url"], cookies_header(access["cookies"])
        key = item_id(url, service)
        note = access.get("note")
        if note and (not key or note.get("noteId") != key):
            raise ValueError("页面返回的笔记与分享链接不一致")
        if note and note.get("type") == "normal":
            raise ImageNote(key, len(note.get("imageList") or []))
    else:
        cookie = profile("read", service)
    node = ROOT / "WechatVideo/_kit/runtime/node/bin"
    result = subprocess.run(
        [py, "-B", "-X", "utf8", HERE / "extract_link.py"],
        cwd=vendor / PINS[package],
        input=dump({"platform": service, "url": url, "item_id": key, "cookie": cookie, "note": note}).encode(),
        capture_output=True,
        timeout=100,
        creationflags=subprocess.CREATE_NO_WINDOW,
        env=dict(os.environ, PATH=str(node) + os.pathsep + os.environ["PATH"], PYTHONIOENCODING="utf-8"),
    )
    if result.returncode or not result.stdout.strip():
        raise ValueError("下载组件启动失败，请检查组件安装")
    try:
        resp = json.loads(result.stdout.splitlines()[-1])
    except ValueError:
        raise ValueError("下载组件没有返回有效的作品数据") from None
    if resp.get("code") == "no_detail" and service == "抖音":
        from fixed_douyin import call, MaterialChallenge
        try:
            note = call('detail', url, key)
        except MaterialChallenge:
            from material_search import record_download_verification
            record_download_verification(url)
            raise
        if str(note.get("aweme_id") or "") != key:
            raise ValueError("抖音作品页没有返回这条视频，请核对作品可见性和 MixCut 抖音账号。")
        return douyin_item(note)
    if "error" in resp:
        raise ValueError(resp["error"])
    item = resp["result"]
    if service == "小红书":
        item["media_referer"] = f"https://{urllib.parse.urlsplit(url).hostname}/"
    return item


def copy_media(addr, target, referer):
    headers = {"User-Agent": AGENT, "Referer": referer, "Accept-Encoding": "identity"}
    if platform(referer) == "小红书":
        headers["Range"] = "bytes=0-"
    total = None
    with target.open("wb") as stream:
        while True:
            req = urllib.request.Request(addr, headers=headers)
            offset = stream.tell()
            with urllib.request.urlopen(req, timeout=40) as response:
                if response.status == 200 and offset == 0:
                    shutil.copyfileobj(response, stream, length=1024 * 1024)
                    length = response.headers.get("Content-Length", "")
                    if length.isdigit() and stream.tell() != int(length):
                        raise ValueError("视频传输不完整")
                    return
                match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", response.headers.get("Content-Range", ""))
                if response.status != 206 or not match:
                    raise ValueError("平台未返回完整的视频数据")
                start, end, size = map(int, match.groups())
                if start != offset or not start <= end < size or total not in (None, size):
                    raise ValueError("平台返回的视频分段不连续")
                total = size
                shutil.copyfileobj(response, stream, length=1024 * 1024)
            if stream.tell() != end + 1:
                raise ValueError("视频传输不完整")
            if stream.tell() == total:
                return
            headers["Range"] = f"bytes={stream.tell()}-"


def save_media(addresses, target, referer):
    for addr in addresses:
        if not isinstance(addr, str) or not addr.startswith(("https://", "http://")):
            continue
        try:
            copy_media(addr, target, referer)
            if "video" in probe(target)[1]:
                return
        except (OSError, ValueError, http.client.HTTPException):
            continue
    raise ValueError("平台没有提供可读取的视频文件，作品可能已删除、为图文或需要登录")


def fetch(db, text, cfg, analyze=None):
    from fixed_douyin import MaterialChallenge
    candidates = urls(text)
    if not candidates:
        raise ValueError("分享文字中没有找到 http 或 https 链接")
    results, previous = [], False
    inbox = DATA / "benchmark_inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    for url in candidates:
        result = {"url": url}
        try:
            service = platform(url)
            if not service:
                raise ValueError("可导入抖音、小红书作品或已登记的食品工厂公开实拍。视频号视频可手动导入 inbox")
            key = item_id(url, service)
            from matching import EXCLUDED_REFERENCE_IDS, excluded_factory_media
            if key in EXCLUDED_REFERENCE_IDS:
                raise ValueError('该作品已移出食品工厂选题范围')
            alias = f"{service}/{key}" if key else url
            seen = db.execute("SELECT ref FROM links WHERE url IN (?,?)", (url, alias)).fetchone()
            if seen:
                result.update(status="跳过", reason="链接或作品已入库", id=seen[0])
                continue
            if previous:
                time.sleep(random.uniform(2, 5))
            previous = True
            progress(f"正在获取第 {len(results) + 1}/{len(candidates)} 条 · {service}")
            if service == "抖音" and not key:
                with urllib.request.build_opener(PlatformRedirect()).open(
                    urllib.request.Request(url, headers={"User-Agent": AGENT}), timeout=25
                ) as response:
                    key = item_id(response.geturl(), service)
                if not key:
                    raise ValueError("无法识别抖音单条作品，请粘贴作品页或 App 分享链接")
            data = upstream(service, url, key)
            key = str(data["item_id"])
            if key in EXCLUDED_REFERENCE_IDS or excluded_factory_media('', source_title=str(data.get('title') or '')):
                raise ValueError('该作品有已登记的排除证据')
            alias = f"{service}/{key}"
            seen = db.execute("SELECT ref FROM links WHERE url=?", (alias,)).fetchone()
            if seen:
                with db:
                    db.execute("INSERT OR IGNORE INTO links VALUES(?,?)", (url, seen[0]))
                result.update(status="跳过", reason="同一作品已入库", id=seen[0])
                continue
            media = data.pop("media", [])
            referer = data.pop("media_referer", url)
            data.update(
                platform=service,
                source_url=url,
                fetched_at=datetime.now(SHANGHAI).isoformat(timespec="seconds"),
            )
            with tempfile.TemporaryDirectory(dir=inbox) as tmp:
                file = Path(tmp) / "video.mp4"
                save_media(media, file, referer)
                digest = sha(file)
                target = inbox / (digest + ".mp4")
                if not target.exists():
                    os.replace(file, target)
                ref, new = import_video(db, target, data)
                if new or not target.with_suffix(".json").exists():
                    atomic(target.with_suffix(".json"), json.dumps(data, ensure_ascii=False, indent=2))
            with db:
                db.executemany(
                    "INSERT OR IGNORE INTO links VALUES(?,?)", [(url, ref["id"]), (alias, ref["id"])]
                )
            result.update(
                status="成功" if new else "跳过", id=ref["id"], reason="已导入" if new else "视频内容已存在"
            )
            if new and analyze:
                try:
                    analyze(ref)
                    result["reason"] += "，已提取模板"
                except Exception as exc:
                    from writing_model import WritingWaitError
                    if isinstance(exc, WritingWaitError):
                        from writing_jobs import defer
                        queued = defer(db, {'action':'extract', 'id':ref['id'], 'rev':ref['rev']}, exc)
                        result['reason'] += '，' + queued['message']
                    else:
                        result["reason"] += "，分析待重试：" + str(exc)
        except ImageNote as exc:
            result.update(status="跳过", reason=str(exc), item_id=exc.key, image_count=exc.images)
        except MaterialChallenge:
            raise
        except Exception as exc:
            result.update(status="失败", reason=str(exc))
        finally:
            results.append(result)
            progress(f"{result['status']} · {url} · {result['reason']}")
    return results
