"""Debug: call TikTokDownloader's Search interface and show what Douyin actually returned."""
import asyncio, contextlib, json, os, sys
from pathlib import Path


async def run(req):
    sys.path.insert(0, str(Path.cwd()))
    from src.application import TikTokDownloader
    from src.interface.search import Search
    async with TikTokDownloader() as app:
        app.check_config()
        await app.check_settings(False)
        params = app.parameter
        s = Search(params, cookie=req["cookie"], keyword=req["keyword"], channel=0, pages=1)
        captured = {}
        orig = s.request_data

        async def spy(*a, **k):
            r = await orig(*a, **k)
            captured.setdefault("responses", []).append(r)
            return r
        s.request_data = spy
        try:
            await s.run()
        except Exception as exc:
            captured["exc"] = f"{type(exc).__name__}: {exc}"
        return captured


req = json.load(sys.stdin)
with open(os.devnull, "w") as sink, contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
    cap = asyncio.run(run(req))
out = {"exc": cap.get("exc")}
for r in cap.get("responses", [])[:2]:
    if isinstance(r, dict):
        out.setdefault("nil", []).append(r.get("search_nil_info")); out.setdefault("resp", []).append({k: (v if not isinstance(v, (list, dict)) else f"{type(v).__name__}[{len(v)}]")
                                           for k, v in r.items()})
    else:
        out.setdefault("resp", []).append(repr(r)[:300])
print(json.dumps(out, ensure_ascii=False, default=str))

