"""Read a published work from the creator's own visible management page."""
import asyncio
import html
import json
import math
import re
from urllib.parse import urlsplit

from publish_events import public_url

target = None
target_description = None
target_posted_after = None
target_work_id = None
result = {"status": "unknown"}

MANAGE = {
    "douyin": "https://creator.douyin.com/creator-micro/content/manage",
    "xiaohongshu": "https://creator.xiaohongshu.com/new/note-manager",
    "tencent": "https://channels.weixin.qq.com/platform/post/list",
}
EMPTY = re.compile(r"暂无(?:任何|相关)?(?:作品|内容|笔记|视频|数据|记录|搜索结果)|还没有(?:发布)?(?:作品|笔记|视频)|(?:没有|未)(?:找到|搜索到)?(?:任何|相关|符合条件的)(?:作品|笔记|视频|内容)|无匹配结果")


async def xhs_account_ready(page):
    # The upload route also serves security checks. Only the owner's note manager proves login.
    await page.goto(MANAGE["xiaohongshu"], wait_until="domcontentloaded", timeout=30000)
    for _ in range(32):
        if urlsplit(page.url).path.startswith("/new/note-manager"):
            if await page.get_by_placeholder("搜索已发布的笔记").first.is_visible():
                return True
            if (await page.get_by_text("审核中", exact=True).first.is_visible()
                    and await page.get_by_text("已发布", exact=True).first.is_visible()):
                return True
        if await page.locator("div[class*='login-box']:visible").first.is_visible():
            return False
        await asyncio.sleep(0.5)
    if urlsplit(page.url).path.startswith("/login"):
        return False
    raise RuntimeError("小红书笔记管理暂未加载，请稍后复检账号。")


async def read_share(frame, card):
    share = card.get_by_text("分享", exact=True).first
    if not await share.is_visible():
        return ""
    await share.hover(timeout=3000)
    copy = frame.get_by_text(re.compile(r"^复制(?:作品)?链接$")).first
    if not await copy.is_visible():
        await share.click(timeout=3000)
    for _ in range(5):
        panels = frame.locator('[role="dialog"]:visible, [role="tooltip"]:visible, [role="menu"]:visible, '
                               '[class*="popover"]:visible, [class*="share-panel"]:visible')
        for panel in await panels.all():
            if not re.search("分享|扫码|复制链接|二维码", await panel.inner_text(timeout=1200)):
                continue
            for a in await panel.locator("a[href]").all():
                link = public_url(await a.get_attribute("href") or "")
                if link:
                    return link
            for field in await panel.locator("input:visible, textarea:visible").all():
                link = public_url(await field.input_value())
                if link:
                    return link
        await asyncio.sleep(0.3)
    return ""


async def find_title(frame, title, platform):
    title_field = frame.get_by_text(title, exact=True)
    matches = await title_field.count()
    if matches > 1:
        return {"status": "ambiguous"}
    if matches == 1 and await title_field.first.is_visible():
        item = title_field.first
        card = item.locator("xpath=ancestor-or-self::*[self::article or self::li or self::tr or "
                            "contains(@class,'content-card') or contains(@class,'video-card') or "
                            "contains(@class,'note-card') or contains(@class,'weui-desktop-table__tr')][1]")
        labels = await card.inner_text(timeout=1200) if await card.count() else ""
        state = next((v for v in ("审核不通过", "审核中", "已发布", "已发表") if v in labels), "")
        candidates = item.locator("xpath=ancestor-or-self::a[@href][1]")
        if await card.count():
            candidates = candidates.or_(card.locator("a[href]"))
        links = set()
        for a in await candidates.all():
            url = public_url(await a.get_attribute("href", timeout=800) or "")
            if url:
                links.add(url)
        link = links.pop() if len(links) == 1 else ""
        creator_link = ""
        if not link and platform == "douyin" and await card.count():
            try:
                current = frame.page
                previous = set(current.context.pages)
                start_url = current.url
                await item.click(timeout=2500)
                for _ in range(16):
                    for tab in current.context.pages:
                        if tab in previous and (tab is not current or tab.url == start_url):
                            continue
                        direct = public_url(tab.url)
                        u = urlsplit(tab.url)
                        if direct and u.hostname in ("www.douyin.com", "www.iesdouyin.com", "v.douyin.com"):
                            link = direct
                            break
                        if (u.scheme == "https" and u.netloc == "creator.douyin.com"
                                and re.fullmatch(r"/creator-micro/work-management/work-detail/\d{15,22}/?", u.path)):
                            creator_link = "https://creator.douyin.com" + u.path
                            work_id = u.path.rstrip("/").rsplit("/", 1)[-1]
                            for anchor in await tab.locator('a[href*="douyin.com/"][href*="/video/"]').all():
                                href = public_url(await anchor.get_attribute("href") or "")
                                if href and urlsplit(href).path.rstrip("/").endswith("/" + work_id):
                                    link = href
                                    break
                    if link or creator_link:
                        break
                    await asyncio.sleep(0.3)
                if not link and not creator_link and await card.is_visible():
                    link = await read_share(frame, card)
            except Exception:
                pass
        return {"status": "found", "platform_state": state, "post_url": link or creator_link,
                "link_kind": "public" if link else "creator" if creator_link else ""}
    return None


def _normal_title(value):
    if not isinstance(value,str): return ''
    value=html.unescape(re.sub(r'<[^>]*>','',value)).replace('\u200b','').replace('\ufeff','')
    return re.sub(r'\s+',' ',value).strip()


def match_douyin_packet(packet, title, description=None, posted_after=None, work_id=None):
    """Only exact top-level string IDs are trusted; search fallback also needs attempt time."""
    if not isinstance(packet,dict) or not isinstance(packet.get('aweme_list'),list):
        return {'status':'unknown','reason':'invalid_packet'}
    wanted=_normal_title(title); desc=_normal_title(description) if description else ''
    if not wanted and not work_id: return {'status':'unknown','reason':'empty_title'}
    if work_id and not re.fullmatch(r'\d{15,22}',str(work_id)): return {'status':'unknown','reason':'invalid_expected_work_id'}
    if not work_id and (not isinstance(posted_after,(int,float)) or isinstance(posted_after,bool) or not math.isfinite(posted_after) or posted_after<=0): return {'status':'unknown','reason':'attempt_time_required'}
    items=packet['aweme_list']; total=packet.get('total')
    if not work_id and (packet.get('has_more') in (True,1,'1') or (isinstance(total,int) and total>len(items))):
        return {'status':'unknown','reason':'incomplete_results'}
    matched={}; invalid=False
    for item in items:
        if not isinstance(item,dict): continue
        uid=item.get('aweme_id')
        values=[_normal_title(item.get(k)) for k in ('caption','item_title')]
        title_match=any(x==wanted or x.startswith(wanted+' ') for x in values)
        if work_id:
            if uid != work_id: continue
        elif not title_match: continue
        if not isinstance(uid,str) or not re.fullmatch(r'\d{15,22}',uid):
            invalid=True;continue
        if not work_id:
            candidate_desc=[_normal_title(item.get(k)) for k in ('caption','item_title','desc')]
            if desc and not any(desc in x for x in candidate_desc): continue
            created=item.get('create_time')
            if not isinstance(created,(int,float)) or isinstance(created,bool) or created<int(posted_after): continue
        else: created=item.get('create_time')
        state=item.get('status_value')
        if not isinstance(state,(str,int)): state=None
        created=int(created) if isinstance(created,(int,float)) and not isinstance(created,bool) else None
        matched[uid]={'status':'found','title':title,'platform_state':str(state) if state is not None else '',
                      'created_at':created,'work_id':uid,'post_url':'https://www.douyin.com/video/'+uid,'link_kind':'public',
                      'match_basis':'work_id' if work_id else 'title_time_description'}
    if invalid: return {'status':'unknown','reason':'invalid_exact_work_id'}
    if len(matched)>1: return {'status':'ambiguous'}
    if len(matched)==1: return next(iter(matched.values()))
    return {'status':'empty','scope':'search'}


async def read_douyin_manager(page, title, description=None, posted_after=None, work_id=None):
    """Observe normal creator-manager responses, reading their raw JSON in Python."""
    packets=[]; tasks=set(); failures=[]
    async def capture(response):
        u=urlsplit(response.url)
        if u.scheme!='https' or u.hostname!='creator.douyin.com' or u.path not in (
                '/janus/douyin/creator/pc/work_search','/janus/douyin/creator/pc/work_list'): return
        try:
            if response.status != 200: return
            packet=json.loads(await response.text())
            packets.append((u.path,packet))
        except Exception:
            failures.append('invalid_response')
    def on_response(response):
        task=asyncio.create_task(capture(response));tasks.add(task);task.add_done_callback(tasks.discard)
    page.on('response',on_response)
    try:
        await page.goto(MANAGE['douyin'],wait_until='domcontentloaded',timeout=35000)
        field=page.get_by_placeholder('搜索作品标题、正文',exact=True).first
        await field.wait_for(state='visible',timeout=20000)
        # Search uses the platform's normal UI; no submission or write is performed.
        await field.fill(title);await field.press('Enter')
        for _ in range(25):
            if any(path.endswith('/work_search') for path,_ in packets): break
            await asyncio.sleep(.4)
        if tasks: await asyncio.gather(*tuple(tasks),return_exceptions=True)
        search=[packet for path,packet in packets if path.endswith('/work_search')]
        if search:
            result=match_douyin_packet(search[-1],title,description,posted_after,work_id)
            if result.get('status')!='empty' or not work_id: return result
        if work_id:
            for path,packet in packets:
                if path.endswith('/work_list'):
                    result=match_douyin_packet(packet,title,description,posted_after,work_id)
                    if result.get('status')=='found': return result
        # A list result cannot establish uniqueness for a search that never returned.
        return {'status':'unknown','scope':'search','reason':'search_response_missing','diagnostic':{'invalid_response_count':len(failures)}}
    finally:
        page.remove_listener('response',on_response)
        if tasks: await asyncio.gather(*tuple(tasks),return_exceptions=True)


async def read_manager(page, platform, title, description=None, posted_after=None, work_id=None):
    if platform == "douyin":
        return await read_douyin_manager(page,title,description,posted_after,work_id)
    failures = []
    page_errors = []
    def failed(request):
        failures.append({"host": urlsplit(request.url).hostname or "", "kind": request.resource_type})
    page.on("requestfailed", failed)
    page.on("pageerror", lambda error: page_errors.append(type(error).__name__))
    response = await page.goto(MANAGE[platform], wait_until="domcontentloaded", timeout=35000)
    if platform == "tencent":
        await open_channels_videos(page)
    searched = False
    for _ in range(18):
        for frame in page.frames:
            if frame.is_detached():
                continue
            hit = await find_title(frame, title, platform)
            if hit:
                if hit.get("status")=="found" and (posted_after is not None or work_id):
                    return {"status":"unknown","reason":"work_identity_or_time_unverified"}
                return hit
            empty = frame.get_by_text(EMPTY).first
            if await empty.is_visible():
                return {"status": "empty", "scope": "search" if searched else "list", "label": (await empty.inner_text())[:48]}
            field = frame.get_by_placeholder(re.compile(r"搜索(?:已发布的)?(?:笔记|作品|视频)|输入(?:笔记|作品|视频)(?:名称|标题)|按标题搜索")).first
            if await field.is_visible() and (not searched or await field.input_value() != title):
                await field.fill(title)
                await field.press("Enter")
                searched = True
                await asyncio.sleep(0.8)
        await asyncio.sleep(0.7)
    try:
        dom = await page.evaluate("""() => ({body_text_length: (document.body?.innerText || '').length,
            body_children: document.body?.children.length || 0, html_length: document.documentElement.outerHTML.length,
            scripts: [...document.scripts].map(s => ({external: !!s.src, host: s.src ? new URL(s.src).hostname : '', inline_length: s.src ? 0 : s.textContent.length})),
            ready: document.readyState})""")
    except Exception:
        dom = {}
    return {"status": "unknown", "scope": "search" if searched else "list",
            "diagnostic": {"document_status": response.status if response else None, "dom": dom,
                           "failed_requests": failures[:20], "page_error_count": len(page_errors)}}


async def open_channels_videos(page):
    # The narrow desktop sidebar shows the video link in a popup after hovering the content group.
    for _ in range(32):
        for frame in page.frames:
            if frame.is_detached():
                continue
            exact = frame.locator("a.finder-ui-desktop-menu__link").filter(has_text=re.compile(r"^视频$"))
            group = frame.locator("li.finder-ui-desktop-menu__sub__wrp").filter(has=exact).first
            opener = group.locator(":scope > a.finder-ui-desktop-menu__sub__link")
            if await opener.is_visible():
                await opener.hover(timeout=3000)
                video = group.locator("a.finder-ui-desktop-menu__link:visible").filter(has_text=re.compile(r"^视频$")).first
                await video.click(timeout=3500)
                return
        await asyncio.sleep(0.5)


identity = None
expected_identity = None
identity_mismatch = False

async def inspect_checked_account(page, platform):
    global result, identity, identity_mismatch
    if platform in ('douyin','xiaohongshu'):
        # Query the ordinary same-origin creator profile endpoint in the checked session.
        endpoint = '/web/api/media/user/info/' if platform == 'douyin' else '/api/galaxy/user/info'
        data = await page.evaluate("""async path => {
          const response=await fetch(path,{credentials:'include'});
          if (!response.ok) throw new Error('profile unavailable');
          const result=await response.json(); return result.user || result.data || {};
        }""", endpoint)
        uid = data.get('uid') if platform == 'douyin' else data.get('userId')
        name = data.get('nickname') if platform == 'douyin' else data.get('userName')
        handle = (data.get('unique_id') or data.get('short_id')) if platform == 'douyin' else data.get('redId')
        avatar = data.get('avatar_thumb') if platform == 'douyin' else data.get('userAvatar')
        if isinstance(avatar,dict):
            urls=avatar.get('url_list') or []; avatar=urls[0] if urls else ''
        from urllib.parse import urlsplit
        import ipaddress
        def public_https(raw):
            if not isinstance(raw,str): return ''
            try:
                u=urlsplit(raw); host=(u.hostname or '').lower()
                allowed=('douyinpic.com','byteimg.com','snssdk.com','xhscdn.com','xiaohongshu.com','toutiaoimg.com','bytecdn.cn')
                if u.scheme!='https' or not host or u.username or u.password or not any(host==domain or host.endswith('.'+domain) for domain in allowed): return ''
                try:
                    if not ipaddress.ip_address(host).is_global: return ''
                except ValueError: pass
                return raw[:2048]
            except ValueError: return ''
        if not isinstance(uid,(str,int)) or not str(uid).strip():
            raise RuntimeError('无法确认平台账号身份，请重试。')
        identity = {'platform_user_id':str(uid).strip(), 'display_name':str(name).strip()[:120] if name else '',
                    'handle':str(handle).strip()[:120] if handle else '', 'avatar_url':public_https(avatar)}
        if expected_identity and identity['platform_user_id'] != expected_identity:
            identity_mismatch = True
            raise RuntimeError('当前平台身份与已绑定账号不一致。')
    if not target:
        return
    try:
        result = await read_manager(page, platform, target, target_description, target_posted_after, target_work_id)
    except Exception as error:
        result = {"status": "unknown", "reason": type(error).__name__}
    result["page"] = urlsplit(page.url).path
    from publish_events import screenshot
    if screenshot:
        try:
            if result["status"] == "unknown":
                result["navigation"] = []
                for frame in page.frames:
                    nav = await frame.evaluate("""() => {
                      const words = /^(首页|内容|内容管理|视频|视频管理|作品|作品管理|视频列表|动态|发表|动态管理|笔记管理|发布管理|发布内容|创作管理|草稿箱)$/;
                      return [...document.querySelectorAll('a,button,[role=menuitem],[class*=menu-item],[class*=menuItem],[aria-label],[title]')]
                        .flatMap(el => {
                          const title = [el.innerText,el.getAttribute('aria-label'),el.title].map(t => (t||'').trim()).find(t=>words.test(t));
                          const path = el.tagName==='A' ? new URL(el.href, location.href).pathname : '';
                          if(!title && !/^(?:\/platform|\/new)\/[a-zA-Z_/-]+$/.test(path)) return [];
                          const parent=el.parentElement;
                          return [{title:title||'', path:/^[a-zA-Z_/-]*$/.test(path)?path:'',
                            tag:el.tagName, classes:typeof el.className==='string'?el.className.slice(0,78):'',
                            parent:typeof parent?.className==='string'?parent.className.slice(0,78):''}];
                        }).slice(0,30);
                    }""")
                    result["navigation"].extend(nav)
            await page.screenshot(path=str(screenshot), timeout=4000)
        except Exception:
            pass
