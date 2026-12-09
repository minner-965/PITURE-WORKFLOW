"""Material search with durable pacing and manual verification events."""
import os
import re
import errno
import sqlite3
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from store import DATA, ROOT

PLATFORMS = ('抖音', '小红书')
INTERVAL_SECONDS = 30
STATE_DIR = Path(os.environ.get('MIXCUT_MATERIAL_SEARCH_DATA', str(DATA)))
NODE = Path(os.environ.get('MIXCUT_MATRIX_WORKSPACE') or ROOT) / 'WechatVideo/_kit/runtime/node/bin/node.exe'
SCRIPT = Path(__file__).with_name('material_search_browser.cjs')


@contextmanager
def _db():
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    db=sqlite3.connect(STATE_DIR/'material-search.sqlite3', timeout=30)
    db.row_factory=sqlite3.Row
    db.executescript('''CREATE TABLE IF NOT EXISTS pacing(id INTEGER PRIMARY KEY CHECK(id=1), next_at REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS verification(id INTEGER PRIMARY KEY AUTOINCREMENT, platform TEXT NOT NULL,
            keyword TEXT NOT NULL, url TEXT NOT NULL, created_at REAL NOT NULL, notified INTEGER NOT NULL DEFAULT 0,
            resolved_at REAL);
        CREATE TABLE IF NOT EXISTS resolved_search(platform TEXT, keyword TEXT, result TEXT NOT NULL,
          PRIMARY KEY(platform,keyword));''')
    db.execute('BEGIN IMMEDIATE')
    if 'last_notified_at' not in {r['name'] for r in db.execute('PRAGMA table_info(verification)')}:
        db.execute('ALTER TABLE verification ADD COLUMN last_notified_at REAL')
    if 'last_probe' not in {r['name'] for r in db.execute('PRAGMA table_info(verification)')}:
        db.execute("ALTER TABLE verification ADD COLUMN last_probe TEXT NOT NULL DEFAULT ''")
    db.commit()
    try:
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


@contextmanager
def _search_lock():
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    with (STATE_DIR/'.material-search.lock').open('a+b') as f:
        if f.tell()==0: f.write(b'0'); f.flush()
        f.seek(0)
        if os.name=='nt':
            import msvcrt
            deadline=time.monotonic()+180
            while True:
                try: msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1); break
                except OSError as exc:
                    if exc.errno not in (errno.EACCES,errno.EAGAIN,errno.EDEADLK): raise
                    if time.monotonic()>=deadline: raise TimeoutError('素材搜索正忙，请稍后重试') from exc
                    time.sleep(.2)
        else:
            import fcntl
            fcntl.flock(f.fileno(),fcntl.LOCK_EX)
        try: yield
        finally:
            f.seek(0)
            if os.name=='nt': msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
            else: fcntl.flock(f.fileno(),fcntl.LOCK_UN)


def _search_url(keyword):
    from urllib.parse import quote
    return 'https://www.douyin.com/search/'+quote(keyword, safe='')


def _search_page_challenged(keyword):
    from fixed_douyin import call, MaterialChallenge
    try: call('probe', _search_url(keyword), key='0')
    except MaterialChallenge: return True
    except (OSError, ValueError, subprocess.TimeoutExpired): return False
    return False


RELATED_FACTORY = ('工厂','厂家','代工','代加工','加工厂','源头','oem','odm','贴牌','生产','车间','流水线','生产线')
RELATED_DOMAIN = ('保健','营养','膳食','益生菌','大健康','药食同源','功能性食品','代餐','蛋白','肽','胶囊','片剂','压片',
                  '固体饮料','粉','食品')
RELATED_OFF_TOPIC = ('招聘','工作','工资','累不累','地址','在哪','价格','多少钱','利润','成本','代发','批发','购买','渠道',
                     '直播','招商','加盟','功效','作用','配方','做法','怎么做','品牌','查询','排名','排行',
                     '标准','新规','规定','政策','采购','避坑','许可','资质','认证','备案','流程','知识',
                     '办法','管理','要求','法规','安全法','添加剂','纳税')


def search_word_allowed(word):
    """Common gate for every added search word: our products, no excluded product, no off-topic or dated word."""
    from factory_product_scope import excluded_terms
    value = str(word or '').strip(); low = value.casefold()
    return (3 <= len(value) <= 20 and not re.search(r'\d', value) and not excluded_terms(value)
            and not any(w in low for w in RELATED_OFF_TOPIC) and any(w in low for w in RELATED_DOMAIN))


def related_word_allowed(word, known=()):
    """A Douyin related search worth searching for factory footage of our products."""
    value = str(word or '').strip()
    return value not in known and search_word_allowed(value) and any(w in value.casefold() for w in RELATED_FACTORY)


MARKETS = ('跨境','进口')
FACTORY_PARTS = ('源头工厂','生产厂家','代加工','加工厂','生产线','工厂','厂家','代工','贴牌','车间','oem','odm')


def keyword_variants(word):
    """Split a keyword into market + product + factory parts and recombine them (user rule, 2026-12-09).

    「进口保健食品ODM」 -> 跨境保健食品ODM, 跨境保健食品, 进口保健食品ODM, 进口保健食品, 保健食品ODM, 保健食品.
    Anything after the factory part (视频, 避坑指南 …) is dropped; a product part alone is kept only when it is
    at least four characters, so 「保健」 or 「食品」 alone is never searched.
    """
    from factory_product_scope import excluded_terms
    value = str(word or '').strip()
    market, rest = '', value
    while (m := next((x for x in MARKETS if rest.startswith(x)), '')):
        market = market or m; rest = rest[len(m):]  # 「进口跨境保健」 keeps 进口 and drops the second market word
    low = rest.casefold()
    hit = min(((low.find(f), f) for f in FACTORY_PARTS if f in low), default=None)
    if hit:
        product, factory = rest[:hit[0]], rest[hit[0]:hit[0]+len(hit[1])]
    else:
        product, factory = rest, ''
    if not any(w in product.casefold() for w in RELATED_DOMAIN) or len(product) < 2:
        return []
    out = []
    for m in dict.fromkeys(('跨境', market, '')):
        for part in dict.fromkeys((factory, '')):
            if m or part or len(product) >= 4: out.append(m + product + part)
    return [w for w in dict.fromkeys(out) if search_word_allowed(w)]


def related_keywords(keyword, known=()):
    """Douyin's own 「大家都在搜」 words for a keyword, filtered to our product range (read from the search page)."""
    from fixed_douyin import call, MaterialChallenge
    try:
        words = call('related', _search_url(keyword))
    except MaterialChallenge:
        with _db() as db: _mark_challenge(db, '抖音', keyword, _search_url(keyword))
        raise
    return list(dict.fromkeys(w.strip() for w in words if related_word_allowed(w, known)))


def _browser(keyword, platform, pages=1):
    import json
    if platform == '抖音':
        from downloads import profile
        import importlib.util
        workspace=Path(os.environ.get('MIXCUT_MATRIX_WORKSPACE',str(ROOT)))
        source=workspace/'WHFactory/project/work/mixcut-windows-main/tools/content-prototypes'
        if not (source/'keyword_fetch.py').is_file(): source=Path(__file__).resolve().parent/'content_prototypes'
        try:
            cookie=profile('read','抖音')
            spec=importlib.util.spec_from_file_location('mixcut_material_keyword_fetch',source/'keyword_fetch.py')
            if spec is None or spec.loader is None: raise OSError('搜索组件不存在')
            mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
            value=mod.search(keyword,cookie,include_search_nil=True,pages=pages)
            if not isinstance(value,dict): return {'error':'抖音搜索接口返回无效结果'}
            if value.get('error'):
                # Douyin sometimes answers a pending challenge with an empty body instead of verify_check;
                # load the search page in the fixed profile to tell a challenge from a plain failure.
                if _search_page_challenged(keyword): return {'items':[], 'search_nil_info':'verify_check', 'url':_search_url(keyword)}
                return {'error':value['error']}
            value['items']=[{'id':key,'url':'https://www.douyin.com/video/'+key,'desc':str(item.get('desc') or '')}
                for item in value.get('items',[]) if isinstance(item,dict) and (key:=str(item.get('id') or '')).isdigit()]
            return value
        except (OSError,subprocess.TimeoutExpired,ValueError,IndexError,UnicodeDecodeError,ImportError):
            return {'error':'抖音搜索接口暂不可用，请检查 MixCut 固定账号档案及网络'}
    folder=DATA/'download-profiles'/platform
    try:
        p=subprocess.run([str(NODE),str(SCRIPT),'search',platform,str(folder),keyword],capture_output=True,
                         timeout=75,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    except (OSError,subprocess.TimeoutExpired) as exc:
        return {'error':'搜索页面暂不可用：'+type(exc).__name__}
    if p.returncode:
        return {'error':'搜索页面未能打开，请检查下载专用窗口或网络'}
    try: value=json.loads(p.stdout.decode('utf8'))
    except (ValueError,UnicodeDecodeError): return {'error':'搜索页面没有返回有效结果'}
    return value if isinstance(value,dict) else {'error':'搜索页面返回格式无效'}


def _pending(db,platform):
    return db.execute('SELECT * FROM verification WHERE platform=? AND resolved_at IS NULL ORDER BY id DESC LIMIT 1',(platform,)).fetchone()


def _mark_challenge(db,platform,keyword,url):
    if not _pending(db,platform):
        db.execute('INSERT INTO verification(platform,keyword,url,created_at) VALUES(?,?,?,?)',(platform,keyword,url,time.time()))
        db.commit()


def record_download_verification(url):
    with _db() as db:
        _mark_challenge(db,'抖音',url,url)


def _paced(db, keyword, platform, pages=1):
    row=db.execute('SELECT next_at FROM pacing WHERE id=1').fetchone()
    if row:
        delay=float(row[0])-time.time()
        if delay>0: time.sleep(delay)
    try: return _browser(keyword,platform,pages) if pages>1 else _browser(keyword,platform)
    finally:
        db.execute('INSERT INTO pacing(id,next_at) VALUES(1,?) ON CONFLICT(id) DO UPDATE SET next_at=excluded.next_at',(time.time()+INTERVAL_SECONDS,))
        db.commit()


def _challenge(result, platform):
    if platform != '抖音': return bool(result.get('challenge'))
    def match(value):
        if isinstance(value,str): return value.strip().lower() == 'verify_check'
        if isinstance(value,dict): return any(match(v) for v in value.values())
        if isinstance(value,list): return any(match(v) for v in value)
        return False
    return match(result.get('search_nil_info'))


ALL_PAGES = 99999  # upstream TikTokDownloader stops when the platform reports has_more=false


def search_material(keyword, platform, *, limit=10):
    """limit=None asks for every result page; otherwise about `limit` results (up to 5 pages)."""
    if platform not in PLATFORMS or not isinstance(keyword,str) or not keyword.strip():
        return {'items':[], 'error':'请提供关键词并选择抖音或小红书'}
    with _search_lock(), _db() as db:
        if _pending(db,platform):
            return {'items':[], 'error':platform+'需要人工验证，已保留搜索进度'}
        keyword=keyword.strip()
        replay = db.execute('SELECT result FROM resolved_search WHERE platform=? AND keyword=?',
                            (platform,keyword)).fetchone()
        if replay:
            db.execute('DELETE FROM resolved_search WHERE platform=? AND keyword=?',(platform,keyword))
        if replay and limit is not None:  # the verification probe saved one page only; an all-pages request searches again
            import json
            result=json.loads(replay[0])
        else:
            pages=ALL_PAGES if limit is None else min(5,max(1,(limit+9)//10))
            result=_paced(db,keyword,platform,pages) if pages>1 else _paced(db,keyword,platform)
        if _challenge(result,platform):
            _mark_challenge(db,platform,keyword.strip(),str(result.get('url') or ''))
            # Pages fetched before the challenge are kept; the caller stops and waits for the user.
            return {'items':result.get('items') or [], 'error':platform+'需要人工验证，已保留搜索进度', 'partial':True}
        if result.get('login'): return {'items':[], 'error':platform+'下载专用账号需要登录'}
        if result.get('error'): return {'items':[], 'error':result['error']}
        items=result.get('items') or []
        return {'items':items, 'error':None}


def verification_status():
    with _db() as db:
        return [dict(row) for row in db.execute('SELECT id,platform,keyword,url,created_at,notified,last_probe FROM verification WHERE resolved_at IS NULL ORDER BY id')]


def claim_verification_events():
    """Claim an unresolved challenge at most once per two hours, across restarts."""
    with _db() as db:
        db.execute('BEGIN IMMEDIATE')
        now=time.time()
        rows=[dict(r) for r in db.execute('SELECT id,platform,keyword,url,created_at FROM verification WHERE resolved_at IS NULL AND (last_notified_at IS NULL OR last_notified_at<=?) ORDER BY id',(now-7200,))]
        if rows: db.executemany('UPDATE verification SET notified=1,last_notified_at=? WHERE id=?',[(now,r['id']) for r in rows])
        return rows


def open_verification_window(platform):
    if platform not in PLATFORMS: raise ValueError('请选择抖音或小红书')
    with _db() as db: event=_pending(db,platform)
    if not event: raise ValueError('该平台没有待处理的验证')
    folder=DATA/'download-profiles'/platform
    try:
        proc=subprocess.Popen([sys.executable,'-B','-X','utf8',str(Path(__file__).resolve()),'--verify',platform],
                              stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                              creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    except OSError as exc: raise ValueError('无法打开官方验证页面') from exc
    return {'platform':platform,'event_id':event['id'],'pid':proc.pid}


def resume_verification(platform):
    """After the user closes the verification window, retry the normal page."""
    if platform not in PLATFORMS: raise ValueError('请选择抖音或小红书')
    with _search_lock(), _db() as db:
        event=_pending(db,platform)
        if not event: return {'resolved':True,'message':'该平台没有待处理验证'}
        download_challenge=platform=='抖音' and event['keyword'].startswith('https://')
        if download_challenge:
            from downloads import item_id
            from fixed_douyin import call, MaterialChallenge
            try:
                url=event['keyword']
                note=call('detail',url,item_id(url,'抖音'))
                if not note:
                    return {'resolved':False,'message':'验证后的作品详情尚未读到'}
                result={'items':[]}
            except (MaterialChallenge,OSError,ValueError) as exc:
                return {'resolved':False,'message':str(exc)}
        else:
            result=_paced(db,event['keyword'],platform)
        if _challenge(result,platform) or result.get('login') or result.get('error'):
            message=result.get('error') or ('页面关闭后，抖音搜索接口仍返回 verify_check'
                                           if _challenge(result,platform) else '抖音登录状态尚未核实')
            db.execute('UPDATE verification SET last_probe=? WHERE id=?',(message,event['id']))
            return {'resolved':False,'message':message}
        if not download_challenge:
            import json
            db.execute('INSERT OR REPLACE INTO resolved_search VALUES(?,?,?)',
                       (platform,event['keyword'],json.dumps(result,ensure_ascii=False)))
        db.execute('UPDATE verification SET resolved_at=? WHERE id=?',(time.time(),event['id']));db.commit()
        return {'resolved':True,'platform':platform,'event_id':event['id']}


def _verification_worker(platform):
    with _db() as db: event=_pending(db,platform)
    if not event: return
    if platform=='抖音':
        from fixed_douyin import call, verification_url
        try:
            if call('verify',verification_url(event['keyword'],event['url'])):
                resume_verification(platform)
        except (OSError,ValueError,subprocess.TimeoutExpired):
            pass
        return
    folder=DATA/'download-profiles'/platform
    try:
        result=subprocess.run([str(NODE),str(SCRIPT),'verify',platform,str(folder),event['keyword']],timeout=660)
        if result.returncode==0: resume_verification(platform)
    except (OSError,subprocess.TimeoutExpired):
        pass  # Keep the event pending; the user can reopen the official page.


if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--verify': _verification_worker(sys.argv[2])
