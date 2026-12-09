"""One single-item request in the matching pinned upstream interpreter."""

import asyncio
import contextlib
import json
import os
from pathlib import Path
import sys


class DetailUnavailable(ValueError):
    """The standalone extractor did not receive a video detail."""


def douyin_item(note):
    if not isinstance(note, dict) or not note.get("video"):
        raise DetailUnavailable("平台未返回公开视频，请核对作品链接或登录下载专用账号")
    if note.get("images"):
        raise ValueError("没有可读取的视频：该作品是图文")
    stats = note.get("statistics") or {}
    return {
        "item_id": str(note["aweme_id"]),
        "title": note.get("desc"),
        "author": (note.get("author") or {}).get("nickname"),
        "likes": stats.get("digg_count"),
        "comments": stats.get("comment_count"),
        "favorites": stats.get("collect_count"),
        "shares": stats.get("share_count"),
        "published_at": note.get("create_time"),
        "media": (note["video"].get("play_addr") or {}).get("url_list", []),
        # These are separate music metadata, never the video soundtrack. The
        # upstream response does not in itself establish reuse rights or that
        # play_url is the complete recording.
        "music": {
            "id": str((note.get("music") or {}).get("id") or ''),
            "title": (note.get("music") or {}).get("title"),
            "author": (note.get("music") or {}).get("author"),
            "duration": (note.get("music") or {}).get("duration"),
            "play_urls": ((note.get("music") or {}).get("play_url") or {}).get("url_list", []),
        },
    }


async def extract(req):
    sys.path.insert(0, str(Path.cwd()))
    if req["platform"] == "小红书":
        from source.application.app import XHS

        async with XHS(
            cookie=req["cookie"],
            download_record=False,
            record_data=False,
            timeout=20,
            max_retry=1,
            language="zh_CN",
        ) as service:
            if req.get("note"):
                from source.expansion import Namespace

                raw = Namespace(req["note"])
                note = service.explore.run(raw)
                if note.get("作品类型") in ("视频", "Video"):
                    addresses = []
                    if ((req["note"].get("video") or {}).get("media") or {}).get("stream"):
                        streams = sorted(service.video.get_video_items(raw), key=lambda s: s.height, reverse=True)
                        for stream in streams:
                            addresses += [stream.masterUrl, *(getattr(stream, "backupUrls", []) or [])]
                    addresses += service.video.deal_video_link(raw, service.manager.video_preference)
                    note["下载地址"] = list(dict.fromkeys(url for url in addresses if url))
            else:
                data = await service.extract(req["url"], download=False, check_record=False)
                note = data[0] if data else {}
        if not note or note.get("作品类型") not in ("视频", "Video"):
            raise ValueError("没有可读取的视频笔记，请检查笔记类型、可见性和下载专用账号的登录状态")
        media = note.get("下载地址") or []
        media = media if isinstance(media, list) else media.split()
        return {
            "item_id": note["作品ID"],
            "title": note.get("作品标题") or (note.get("作品描述") or "")[:80],
            "author": note.get("作者昵称"),
            "likes": note.get("点赞数量"),
            "comments": note.get("评论数量"),
            "favorites": note.get("收藏数量"),
            "shares": note.get("分享数量"),
            "published_at": note.get("发布时间"),
            "media": media,
        }
    from src.application import TikTokDownloader
    from src.application.main_server import APIServer, Detail

    async with TikTokDownloader() as app:
        app.check_config()
        await app.check_settings(False)
        api = APIServer(app.parameter, app.database)
        resp = await api.handle_detail(Detail(detail_id=req["item_id"], cookie=req["cookie"], source=True))
        return douyin_item(resp.data)


if __name__ == "__main__":
    req = json.load(sys.stdin)
    try:
        # Upstream uses Rich and may echo request parameters. Keep its console entirely private.
        with (
            open(os.devnull, "w") as sink,
            contextlib.redirect_stdout(sink),
            contextlib.redirect_stderr(sink),
        ):
            item = asyncio.run(extract(req))
        out = {"result": item}
    except DetailUnavailable as exc:
        out = {"error": str(exc), "code": "no_detail"}
    except Exception as exc:
        # Never send cookie contents or temporary media URLs to the editor.
        reason = (
            str(exc)
            if type(exc) is ValueError and str(exc).startswith(("没有可读取", "平台未返回"))
            else type(exc).__name__
        )
        out = {"error": "无法读取该作品：" + reason}
    print(json.dumps(out, ensure_ascii=False))
