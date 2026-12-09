"""Douyin video keyword search through the pinned TikTokDownloader (same upstream as stage 07).
stdin: {"keyword": "...", "cookie": "...", "pages": 1}; stdout: one JSON line {"items": [...]}"""
import asyncio, contextlib, json, os, sys
from pathlib import Path


async def run(req):
    sys.path.insert(0, str(Path.cwd()))
    from src.application import TikTokDownloader
    from src.application.main_server import APIServer
    from src.models import VideoSearch

    async with TikTokDownloader() as app:
        app.check_config()
        await app.check_settings(False)
        api = APIServer(app.parameter, app.database)
        receipt = []
        original = None
        if req.get('include_search_nil'):
            from src.interface.search import Search
            original = Search.request_data
            async def observe(instance, *args, **kwargs):
                value = await original(instance, *args, **kwargs)
                if isinstance(value, dict) and any(k in value for k in ('status_code','data','search_nil_info')):
                    receipt.append({'search_nil_info':value.get('search_nil_info'), 'status_code':value.get('status_code')})
                return value
            Search.request_data = observe
        try:
            resp = await api.handle_search(VideoSearch(keyword=req["keyword"], cookie=req["cookie"],
                                                       pages=req.get("pages", 1), source=False))
        finally:
            if original is not None: Search.request_data = original
        if req.get('include_search_nil'):
            if not receipt: raise RuntimeError('搜索接口没有返回可验证响应')
            def challenged(value):
                if isinstance(value,str): return value.strip().lower()=='verify_check'
                if isinstance(value,dict): return any(challenged(v) for v in value.values())
                if isinstance(value,list): return any(challenged(v) for v in value)
                return False
            if any(r['status_code'] not in (None,0,'0') for r in receipt) and not challenged([r['search_nil_info'] for r in receipt]):
                raise RuntimeError('搜索接口返回错误状态')
            return resp.data or [], [r['search_nil_info'] for r in receipt]
        if not resp.data:
            raise RuntimeError(f"empty: {getattr(resp, 'message', '')}")
        return resp.data


if __name__ == "__main__":
    req = json.load(sys.stdin)
    try:
        with open(os.devnull, "w") as sink, contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
            result = asyncio.run(run(req))
        data, receipt = result if req.get('include_search_nil') else (result, None)
        items = []
        for d in data:
            if not isinstance(d, dict):
                continue
            items.append({k: d.get(k) for k in ("id", "desc", "nickname", "type", "duration", "digg_count",
                                               "comment_count", "collect_count", "share_count", "create_time",
                                               "height", "width")})
        out = {"items": items, "raw_keys": sorted(data[0].keys()) if data and isinstance(data[0], dict) else []}
        if req.get('include_search_nil'): out['search_nil_info'] = receipt
    except Exception as exc:
        out = {"error": f"搜索接口未完成：{type(exc).__name__}"}
    print(json.dumps(out, ensure_ascii=False))
