"""Account-scoped Chromium profiles for Douyin's background publisher."""

import asyncio
from contextlib import asynccontextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import time
from urllib.parse import urlsplit


def profile_location(account_file):
    account = Path(account_file).stem.removeprefix('douyin_')
    if not re.fullmatch(r'[0-9a-f]{32}', account, re.IGNORECASE):
        raise ValueError('抖音浏览器档案需要正式的 MixCut 账号编号。')
    return Path(os.environ['MIXCUT_SIDECAR_STATE']) / 'browser-profiles' / 'douyin' / account.lower()


async def visit_local_storage(context, origins, *, seed):
    collected = []
    page = await context.new_page()
    try:
        for record in origins:
            origin = record['origin']
            parsed = urlsplit(origin)
            if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.path:
                raise ValueError('抖音浏览器档案包含无效的登录来源。')
            url = origin + '/__mixcut_storage_migration__'
            # Fulfil this request in-process. No session contents or migration requests leave Chromium.
            async def migration_page(route):
                await route.fulfill(body='<meta charset="utf-8">', content_type='text/html')

            await page.route(url, migration_page)
            try:
                await page.goto(url, wait_until='domcontentloaded')
                if seed:
                    await page.evaluate('items => { localStorage.clear(); for (const item of items) localStorage.setItem(item.name, item.value) }',
                                        record.get('localStorage', []))
                else:
                    items = await page.evaluate('() => Object.entries(localStorage).map(([name, value]) => ({name, value}))')
                    collected.append({'origin': origin, 'localStorage': items})
            finally:
                await page.unroute(url, migration_page)
    finally:
        await page.close()
    return collected


def atomic_text(path, value):
    temporary = path.with_suffix('.pending')
    temporary.write_text(value, encoding='utf-8')
    temporary.replace(path)


def state_matches(expected, actual):
    first = {(item['domain'], item['path'], item['name']): item['value'] for item in expected.get('cookies', [])
             if item.get('expires', -1) < 0 or item['expires'] > time.time()}
    second = {(item['domain'], item['path'], item['name']): item['value'] for item in actual['cookies']}
    storage = {entry['origin']: dict((i['name'], i['value']) for i in entry.get('localStorage', []))
               for entry in actual['origins']}
    return (all(second.get(key) == value for key, value in first.items()) and
            all(all(storage.get(entry['origin'], {}).get(item['name']) == item['value']
                    for item in entry.get('localStorage', [])) for entry in expected.get('origins', [])))


@asynccontextmanager
async def douyin_context(playwright, account_file, *, args, permissions=None, user_verification=False):
    source = Path(account_file)
    if source.stem.removeprefix('douyin_').startswith('qr-'):
        # This is the verification of a newly scanned, unassigned QR session.
        browser = await playwright.chromium.launch(headless=True, channel='chromium', args=args)
        try:
            yield await browser.new_context(storage_state=str(source), permissions=permissions)
        finally:
            await browser.close()
        return

    profile = profile_location(source)
    profile.mkdir(parents=True, exist_ok=True)
    marker = profile / '.mixcut-login-seed'
    session_file = profile / '.mixcut-session-cookies.json'
    data = source.read_bytes()
    fingerprint = hashlib.sha256(data).hexdigest()
    launch = {'headless': True, 'channel': 'chromium', 'args': args}
    if permissions:
        launch['permissions'] = permissions
    if not marker.is_file() or marker.read_text(encoding='ascii') != fingerprint:
        expected = json.loads(data)
        seeding = await playwright.chromium.launch_persistent_context(str(profile), **launch)
        try:
            await seeding.clear_cookies()
            await seeding.add_cookies(expected.get('cookies', []))
            await visit_local_storage(seeding, expected.get('origins', []), seed=True)
            # Chromium commits its DOMStorage asynchronously even after a page has been closed.
            await asyncio.sleep(3)
        finally:
            await seeding.close()
    else:
        expected = None
    context = await playwright.chromium.launch_persistent_context(str(profile), **{**launch, 'headless': not user_verification})
    verified = False
    try:
        if expected is not None:
            session = [cookie for cookie in expected.get('cookies', []) if cookie.get('expires', -1) < 0]
        else:
            session = json.loads(session_file.read_text(encoding='utf-8')) if session_file.is_file() else []
        if session:
            await context.add_cookies(session)
        if expected is not None:
            items = await visit_local_storage(context, expected.get('origins', []), seed=False)
            if not state_matches(expected, {'origins': items, 'cookies': await context.cookies()}):
                raise RuntimeError('抖音浏览器档案迁移后复读未通过，原登录文件已保留。')
            atomic_text(session_file, json.dumps(session))
            atomic_text(marker, fingerprint)
        verified = True
        from publish_events import progress
        progress('douyin_profile', detail=profile.name)
        yield context
    finally:
        try:
            if verified:
                atomic_text(session_file, json.dumps([cookie for cookie in await context.cookies()
                                                      if cookie.get('expires', -1) < 0]))
        finally:
            await context.close()
