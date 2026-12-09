"""TikTokDownloader search worker. JSON stdin/stdout; never prints cookies."""
import asyncio, contextlib, json, os, sys
from pathlib import Path

async def search(req):
    sys.path.insert(0, str(Path.cwd()))
    from src.application import TikTokDownloader
    from src.application.main_server import APIServer
    from src.models import VideoSearch
    async with TikTokDownloader() as app:
        app.check_config()
        await app.check_settings(False)
        result = await APIServer(app.parameter, app.database).handle_search(
            VideoSearch(keyword=req['keyword'], cookie=req['cookie'], pages=1, source=False))
        if not result.data:
            raise ValueError('搜索无结果或平台要求验证，请在下载专用窗口处理后重试')
        return [{k: d.get(k) for k in ('id','desc','music_title','music_author','music_url')}
                for d in result.data if isinstance(d, dict)]

if __name__ == '__main__':
    req = json.load(sys.stdin)
    try:
        with open(os.devnull, 'w') as sink, contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
            data = asyncio.run(search(req))
        print(json.dumps({'items':data}, ensure_ascii=False))
    except Exception:
        print(json.dumps({'error':'搜索失败或平台要求验证，请使用下载专用窗口完成验证后重试'}, ensure_ascii=False))
