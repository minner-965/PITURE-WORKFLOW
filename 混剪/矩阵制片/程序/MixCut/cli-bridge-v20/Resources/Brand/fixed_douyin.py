"""Use the installed publishing profile for Douyin material requests."""
import asyncio
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import time
from urllib.parse import urlencode, urlsplit
from uuid import UUID


class MaterialChallenge(ValueError):
    pass


def runtime():
    from runtime_root import runtime_root
    root = runtime_root()
    with sqlite3.connect((root / 'mixcut.db').as_uri()+'?mode=ro', uri=True) as db:
        preferred = db.execute('SELECT ExtraInboxAccountId FROM PublishPreferences WHERE id=1').fetchone()
        accounts = db.execute("""SELECT Id FROM PublishAccounts
            WHERE Platform='douyin' AND Paused=0 AND LoginStatus='ok' AND PlatformUserId!=''
            ORDER BY Id""").fetchall()
    accounts = [UUID(row[0]).hex for row in accounts]
    preferred = UUID(preferred[0]).hex if preferred and preferred[0] else ''
    account = preferred if preferred in accounts else next(iter(accounts), '')
    if not account:
        raise ValueError('没有可用的 MixCut 抖音登录档案')
    sidecar = root / 'sidecar'
    release = (sidecar / 'current.txt').read_text(encoding='utf-8-sig').strip()
    if not re.fullmatch('[0-9a-f]{16}', release):
        raise ValueError('发布组件版本无效')
    active = sidecar / 'releases' / release
    return active, sidecar / 'state', account


def call(operation, target='', key='', wait=True):
    active, state, account = runtime()
    python = active / 'venv/Scripts/python.exe'
    env = dict(os.environ, PLAYWRIGHT_BROWSERS_PATH=str(active / 'browsers'),
               MIXCUT_SIDECAR_STATE=str(state))
    cmd = [str(python), '-I', '-B', str(Path(__file__).resolve()), operation, str(active), account, target, key]
    options = {'env':env,'creationflags':getattr(subprocess,'CREATE_NO_WINDOW',0)}
    if not wait:
        return subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, **options).pid
    run = subprocess.run(cmd, capture_output=True, timeout=650 if operation == 'verify' else 110, **options)
    try:
        reply = json.loads(run.stdout)
    except ValueError:
        raise ValueError('抖音固定浏览器档案暂时不可用') from None
    if reply.get('challenge'):
        raise MaterialChallenge('抖音要求人工验证，素材任务已停在待处理')
    if reply.get('error'):
        raise ValueError(reply['error'])
    return reply['result']


def verification_url(keyword, url):
    parsed = urlsplit(url)
    if parsed.scheme == 'https' and parsed.hostname in ('www.douyin.com','creator.douyin.com'):
        return url
    from urllib.parse import quote
    return 'https://www.douyin.com/search/'+quote(keyword, safe='')


async def worker(operation, active, account, target, key):
    sys.path.insert(0, active)
    from patchright.async_api import async_playwright
    from douyin_profile import douyin_context
    from publish_events import (_DOUYIN_CHALLENGE, _DOUYIN_CHALLENGE_TEXT,
                                douyin_verification, DouyinVerificationPending)
    login = Path(os.environ['MIXCUT_SIDECAR_STATE']) / 'cookies' / f'douyin_{account}.json'
    manual = operation == 'verify'
    args = ['--no-sandbox','--disable-blink-features=AutomationControlled']
    async with async_playwright() as playwright:
        launch = {'user_verification':True} if manual else {}
        async with douyin_context(playwright, login, args=args, **launch) as context:
            if operation == 'cookies':
                return {'result':await context.cookies('https://www.douyin.com/')}
            if operation == 'related':
                # Read the 「大家都在搜」 words Douyin attaches to the videos of a normal search page.
                page = await context.new_page()
                words = []
                async def collect(response):
                    if '/aweme/v1/web/general/search/single/' not in response.url:
                        return
                    try:
                        data = await response.json()
                    except Exception:
                        return
                    for item in data.get('data') or []:
                        groups = (((item or {}).get('aweme_info') or {}).get('suggest_words') or {}).get('suggest_words') or []
                        for group in groups:
                            words.extend(str(w.get('word') or '') for w in group.get('words') or [])
                page.on('response', collect)
                await page.goto(verification_url('', target), wait_until='domcontentloaded', timeout=45000)
                for step in range(16):
                    try:
                        await douyin_verification(page, '素材搜索')
                    except DouyinVerificationPending:
                        return {'challenge':True}
                    if step == 8:
                        await page.mouse.wheel(0, 3000)
                    await asyncio.sleep(1)
                return {'result':[w for w in words if w]}
            page = await context.new_page()
            if manual:
                await page.goto(target, wait_until='domcontentloaded', timeout=45000)
                deadline = time.monotonic() + 600
                clear_count = 0
                while not page.is_closed() and time.monotonic() < deadline:
                    try:
                        visible = any([await item.is_visible()
                                       for frame in page.frames
                                       for pattern in (frame.locator(_DOUYIN_CHALLENGE),frame.get_by_text(_DOUYIN_CHALLENGE_TEXT))
                                       for item in await pattern.all()])
                    except Exception:
                        if page.is_closed():
                            break
                        await asyncio.sleep(1)
                        continue
                    if visible:
                        clear_count = 0
                    else:
                        clear_count += 1
                        if clear_count >= 8:
                            return {'result':True}
                    await asyncio.sleep(1)
                return {'result':page.is_closed()}
            matches = []
            async def read(response):
                if '/aweme/v1/web/aweme/detail/' not in response.url:
                    return
                try:
                    data = await response.json()
                except Exception:
                    return
                note = data.get('aweme_detail') or {}
                if str(note.get('aweme_id') or '') == key:
                    matches.append(note)
            page.on('response', read)
            await page.goto(verification_url('', target), wait_until='domcontentloaded', timeout=45000)
            for _ in range(16):
                try:
                    await douyin_verification(page, '素材下载')
                except DouyinVerificationPending:
                    return {'challenge':True}
                if matches:
                    return {'result':matches[0]}
                await asyncio.sleep(.5)
            return {'result':{}}


if __name__ == '__main__':
    try:
        result = asyncio.run(worker(*sys.argv[1:]))
        print(json.dumps(result))
    except Exception as error:
        print(json.dumps({'error':'抖音固定浏览器档案操作未完成（'+type(error).__name__+'）'}))
