"""Normal HTTPS reads of independently published sources for the four-account project."""
from datetime import datetime, timezone
from collections import Counter
import gzip
from io import BytesIO
from hashlib import sha256
import html
import json
import os
from pathlib import Path
import re
import tempfile
import time
import unicodedata
import zlib
from xml.etree import ElementTree
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request

from bs4 import BeautifulSoup
import click

from cli_anything.wechat_public.core.archive import ACCOUNTS, IDENTITIES, effective_through


HOSTS = {'www.amz123.com', 'www.chwang.com', 'www.cifnews.com', 'www.amz520.com'}
RESTRICTION = re.compile(r'当前环境异常|请完成下方验证|请完成安全验证|请输入验证码以继续|验证后继续|请登录后查看全文|登录后查看全文|订阅后查看全文|阅读剩余内容需付费|访问过于频繁|verify you are human|checking your browser', re.I)


class SourceProblem(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def validate_url(url):
    parts = urlsplit(url)
    if parts.scheme != 'https' or parts.hostname not in HOSTS or parts.username or parts.password or parts.port not in (443, None):
        raise SourceProblem('invalid_source', '必须是此项目已识别的公开来源 HTTPS 文章链接')
    if not re.fullmatch(r'/(?:t/[\w-]+|(?:article|baike)/[\w-]+|articles?/\d+\.html|amzarticles?/\d+\.html)/?', parts.path):
        raise SourceProblem('invalid_source', '没有识别为公开文章路径')
    return parts.hostname


class SamePublisher(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if validate_url(newurl) != validate_url(req.full_url):
            raise SourceProblem('redirect', '来源离开了原发布站')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fingerprint(data):
    return sha256(data).hexdigest()


def normalized(text):
    return ''.join(unicodedata.normalize('NFKC', text).split())


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def output(record):
    click.echo(json.dumps(record, ensure_ascii=False))


def atomic_new(path, data, accept_existing=False):
    """Publish a complete immutable record without overwriting an earlier capture."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.capture-', delete=False) as f:
        tmp = Path(f.name)
        f.write(data)
    try:
        try:
            os.link(tmp, path)
        except FileExistsError:
            if not accept_existing and path.read_bytes() != data:
                raise SourceProblem('conflict', '已有来源记录内容不符')
    finally:
        tmp.unlink(missing_ok=True)


def html_response(response, limit):
    raw = response.read(limit + 1)
    if len(raw) > limit:
        raise SourceProblem('size_limit', '传输页面超过大小限制')
    coding = (response.headers.get('Content-Encoding') or 'identity').lower()
    try:
        if coding == 'gzip':
            with gzip.GzipFile(fileobj=BytesIO(raw)) as compressed:
                raw = compressed.read(limit + 1)
        elif coding == 'deflate':
            decoder = zlib.decompressobj()
            raw = decoder.decompress(raw, limit + 1)
            if len(raw) <= limit and not decoder.eof:
                raise SourceProblem('encoding', '不完整的 deflate 页面')
        elif coding not in ('identity', ''):
            raise SourceProblem('encoding', '无法读取页面编码 ' + coding)
    except (gzip.BadGzipFile, EOFError, zlib.error) as exc:
        raise SourceProblem('encoding', '收到不完整的压缩响应') from exc
    if len(raw) > limit:
        raise SourceProblem('size_limit', '解码页面超过大小限制')
    return raw


def fetch(url, timeout):
    host = validate_url(url)
    try:
        req = Request(url, headers={'Accept': 'text/html', 'Accept-Encoding': 'gzip, deflate',
                                    'User-Agent': 'WeChatPublicArchive/0.1'})
        with build_opener(SamePublisher()).open(req, timeout=timeout) as response:
            if validate_url(response.geturl()) != host:
                raise SourceProblem('redirect', '来源变更')
            raw = html_response(response, 8_000_000)
    except HTTPError as exc:
        code = 'restricted' if exc.code in (401, 403, 429) else 'http_error'
        raise SourceProblem(code, f'HTTP {exc.code}') from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise SourceProblem('network_error', str(exc)) from exc
    soup = BeautifulSoup(raw.decode('utf-8-sig', errors='replace'), 'html.parser')
    for node in reversed(soup.select('script, style, template, noscript, [hidden], [aria-hidden="true"]')):
        node.decompose()
    for node in reversed(soup.find_all(style=True)):
        if re.search(r'display\s*:\s*none|visibility\s*:\s*hidden', node.get('style', ''), re.I):
            node.decompose()
    if RESTRICTION.search(soup.get_text(' ', strip=True)):
        raise SourceProblem('restricted', '公开页面显示验证、登录或付费提示')
    return soup


def official_identity(url):
    """Only compare the public article identity; never retain ancillary share parameters."""
    try:
        url = html.unescape(url).rstrip('。；，）)]} ')
        parts = urlsplit(url)
        if parts.hostname != 'mp.weixin.qq.com' or parts.scheme != 'https' or parts.username or parts.password:
            return None
        if re.fullmatch(r'/s/[\w-]{10,100}', parts.path):
            return 'https://mp.weixin.qq.com' + parts.path
        q = parse_qs(parts.query)
        if parts.path == '/s' and all(len(q.get(k, [])) == 1 for k in ('__biz', 'mid', 'idx', 'sn')):
            if q['mid'][0].isdigit() and q['idx'][0].isdigit() and re.fullmatch('[0-9a-fA-F]{32}', q['sn'][0]):
                return 'https://mp.weixin.qq.com/s?' + urlencode([(k, q[k][0]) for k in ('__biz', 'mid', 'idx', 'sn')])
    except ValueError:
        return None
    return None


def inspect_page(url, soup):
    if urlsplit(url).hostname == 'www.chwang.com':
        from cli_anything.wechat_public.core.chwang_sources import read_citation
        details = read_citation(soup, url)
        return {**details, 'author_pages': {}, 'visible_text': soup.get_text(' ', strip=True)}
    def txt(node):
        return node.get_text(' ', strip=True) if node else ''

    def meta(prop):
        node = soup.find('meta', attrs={'property': prop})
        return node.get('content', '') if node else ''

    title = txt(soup.select_one('.article-detail-title, h1')) or meta('og:title')
    authors = {}
    author_selector = 'section.article-detail-author > a[href], .detail-center a.author-name[href]' if urlsplit(url).hostname == 'www.amz123.com' else 'a[href]'
    for a in soup.select(author_selector):
        label = txt(a)
        for key, (name, _) in IDENTITIES.items():
            if normalized(label) == normalized(name) and re.search(r'/(?:author-|observer/|amzsource/|author/)', a['href']):
                authors[key] = urljoin(url, a['href'])
    region = soup.select_one('#amz-content, .article-detail__richTxt, .article-detail__content, article .article-content, #js_content, article, .article-content, .article-body')
    body = region.get_text('\n', strip=True) if region else ''
    date_node = soup.select_one('.article-time, .article-detail__time, time, .publish-time')
    display = txt(date_node) or meta('article:published_time')
    m = re.search(r'\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2})?', display)
    references = set()
    for a in soup.select('a[href]'):
        value = official_identity(a['href'])
        if value:
            references.add(value)
    visible = soup.get_text(' ', strip=True)
    for u in re.findall(r'https://mp\.weixin\.qq\.com/s[^\s<>"\u3000]+', visible):
        value = official_identity(u)
        if value:
            references.add(value)
    return {
        'title': title, 'author_pages': authors, 'site_date': m[0] if m else '',
        'body': body, 'original_links': sorted(references), 'visible_text': visible,
    }


def matches(batch, account, title):
    config = read_json(batch / 'collection-scope.json')['accounts'][account]
    return [a for a in read_json(batch / 'queue.json')['articles']
            if a['account_key'] == account and a['in_range'] is True
            and config['collect_from'] <= str(a.get('published_at') or '')[:10] <= effective_through(config).isoformat()
            and normalized(a['title']) == normalized(title)]


def capture_edition(batch, account, url, timeout, expected_title=None):
    host = validate_url(url)
    base = batch / 'sources' / account / 'public-index' / 'cli-editions'
    key = fingerprint(url.encode())[:24]
    receipt = base / (key + '.json')
    if receipt.exists():
        old = read_json(receipt)
        if expected_title and normalized(old['title']) != normalized(expected_title):
            raise SourceProblem('title_mismatch', '已有来源与此次目录题名不符')
        if old.get('source_url') != url or fingerprint((base / old['text_path']).read_bytes()) != old['body_sha256']:
            raise SourceProblem('conflict', '已有版本与正文不一致')
        return {'status': 'already_present', 'title': old['title'], 'source_url': url}
    p = inspect_page(url, fetch(url, timeout))
    if expected_title and normalized(p['title']) != normalized(expected_title):
        raise SourceProblem('title_mismatch', '来源网页题名与目录条目不符')
    found = matches(batch, account, p['title'])
    if len(found) != 1 or account not in p['author_pages'] or len(p['body']) < 100 or not p['site_date']:
        raise SourceProblem('unconfirmed', f'题名命中 {len(found)}，作者 {account in p["author_pages"]}，正文 {len(p["body"])} 字，站内日期 {p["site_date"] or "未知"}')
    config = read_json(batch / 'collection-scope.json')['accounts'][account]
    if not config['collect_from'] <= p['site_date'][:10] <= effective_through(config).isoformat():
        raise SourceProblem('outside', '作者版的站内日期超出当前收集范围')
    content = (p['body'].strip() + '\n').encode('utf8')
    digest = fingerprint(content)
    record = {
        'account_key': account, 'account': IDENTITIES[account][0], 'title': p['title'],
        'catalog_id': found[0]['id'], 'source_url': url, 'author_url': p['author_pages'][account],
        'host': host, 'site_date': p['site_date'], 'body_sha256': digest, 'body_chars': len(p['body']),
        'text_path': 'texts/' + key + '-' + digest[:12] + '.txt', 'wechat_original': False,
        'linked_wechat_articles': p['original_links'],
        'kind': '与微信目录同题的署名作者专栏版', 'checked_at': datetime.now(timezone.utc).isoformat(),
    }
    atomic_new(base / record['text_path'], content)
    atomic_new(receipt, (json.dumps(record, ensure_ascii=False, indent=2) + '\n').encode(), accept_existing=True)
    return {'status': 'saved_edition', 'title': p['title'], 'site_date': p['site_date'], 'source_url': url, 'body_chars': record['body_chars'], 'receipt': str(receipt)}


@click.group()
def sources():
    """Independently published author editions and links to the originals."""


@sources.command('progress')
@click.pass_context
def progress_cmd(ctx):
    """Read collection receipts and check each archived column body's digest."""
    batch = ctx.obj['batch'].resolve()
    totals = Counter()
    accounts = {}
    for account in ACCOUNTS:
        public = batch / 'sources' / account / 'public-index'
        editions = public / 'cli-editions'
        stats = Counter()
        for file in editions.glob('*.json'):
            receipt = read_json(file)
            dest = (editions / receipt['text_path']).resolve()
            if (receipt.get('account_key') != account or receipt.get('wechat_original') is not False
                    or not dest.is_relative_to((editions / 'texts').resolve())
                    or not dest.is_file() or fingerprint(dest.read_bytes()) != receipt['body_sha256']):
                raise click.ClickException(f'收据正文核验失败：{file.name}')
            stats['signed_editions'] += 1
        refs = [read_json(f) for f in (public / 'cli-references').glob('*.json')]
        stats['source_links'] = sum(r.get('status') == 'publisher_link_verified' for r in refs)
        for item in (batch / 'reader' / account / 'items').glob('*.json'):
            meta = read_json(item)
            body = (batch / 'sources' / account / str(meta.get('body_path') or '')).resolve()
            if meta.get('account') == IDENTITIES[account][0] and body.is_relative_to((batch / 'sources' / account / 'texts').resolve()) and body.is_file() and body.stat().st_size:
                stats['wechat_bodies'] += 1
        jobs = []
        for file in (editions / 'progress').glob('*.json'):
            job = read_json(file)
            jobs.append({'status': job.get('status'), 'updated_at': job.get('updated_at'),
                         'results': dict(Counter(v['status'] for v in job.get('results', {}).values()))})
        totals.update(stats)
        accounts[account] = {**{k: stats[k] for k in ('wechat_bodies', 'signed_editions', 'source_links')}, 'jobs': jobs}
    output({'read_at': datetime.now(timezone.utc).isoformat(), 'mode': 'cli_receipts', 'network_used': False,
            'totals': dict(totals), 'accounts': accounts})


@sources.command('lookup')
@click.argument('phrase')
@click.option('--provider', type=click.Choice(['bing', 'sogou']), default='bing')
def lookup_cmd(phrase, provider):
    """Look up a public title through a normal search page. Results are only leads."""
    if len(phrase) > 160:
        raise click.ClickException('检索词太长')
    if provider == 'bing':
        url = 'https://www.bing.com/search?' + urlencode({'q': phrase, 'format': 'rss', 'setlang': 'zh-hans'})
    else:
        url = 'https://weixin.sogou.com/weixin?' + urlencode({'type': '2', 'query': phrase})
    try:
        request = Request(url, headers={'User-Agent': 'WeChatPublicArchive/0.1', 'Accept-Encoding': 'gzip, deflate'})
        allowed = {'www.bing.com', 'cn.bing.com'} if provider == 'bing' else {'weixin.sogou.com'}
        class SearchRedirect(HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                p = urlsplit(newurl)
                if p.scheme != 'https' or p.hostname not in allowed or 'antispider' in p.path:
                    raise click.ClickException('检索服务转至其他来源或验证页，已停止')
                return super().redirect_request(req, fp, code, msg, headers, newurl)
        with build_opener(SearchRedirect()).open(request, timeout=18) as response:
            raw = response.read(1_500_001)
            if len(raw) > 1_500_000:
                raise click.ClickException('检索返回超过大小限制')
            if urlsplit(response.geturl()).hostname not in ('www.bing.com', 'cn.bing.com', 'weixin.sogou.com'):
                raise click.ClickException('检索返回外部登录或验证页面，已停止')
            if 'antispider' in urlsplit(response.geturl()).path:
                raise click.ClickException('检索服务显示验证页，已停止')
            coding = (response.headers.get('Content-Encoding') or 'identity').lower()
            charset = response.headers.get_content_charset()
        if coding == 'gzip' or raw.startswith(b'\x1f\x8b'):
            with gzip.GzipFile(fileobj=BytesIO(raw)) as compressed:
                raw = compressed.read(4_000_001)
        elif coding == 'deflate':
            raw = zlib.decompressobj().decompress(raw, 4_000_001)
        elif coding not in ('identity', ''):
            raise click.ClickException('检索服务返回未知编码 ' + coding)
        if len(raw) > 4_000_000:
            raise click.ClickException('解压后的检索内容超过大小限制')
        if provider == 'bing':
            doc = ElementTree.fromstring(raw)
            if not doc.tag.endswith('rss'):
                raise click.ClickException('搜索引擎未返回公开 RSS')
            results = [dict(title=n.findtext('title'), link=n.findtext('link')) for n in doc.findall('.//item')]
        else:
            soup = BeautifulSoup(raw, 'html.parser', from_encoding=charset)
            if re.search(r'访问过于频繁|访问异常|安全验证|验证码|antispider', soup.get_text(' ', strip=True), re.I):
                raise click.ClickException('搜狗页面要求验证，已停止')
            results = [dict(title=a.get_text(' ', strip=True), link=urljoin(url, a['href']))
                       for a in soup.select('ul.news-list h3 a[href]')]
            if not results and not re.search(r'没有找到|未找到|没有搜到|暂无搜索结果', soup.get_text(' ', strip=True)):
                raise click.ClickException('检索页没有可核实的结果列表或无结果提示')
        output({'provider': provider, 'phrase': phrase, 'status': 'search_results_only', 'results': results[:12]})
    except (OSError, URLError, ElementTree.ParseError) as exc:
        raise click.ClickException(f'公开检索不可用：{exc}') from exc


@sources.command('inspect')
@click.argument('url')
@click.option('--timeout', default=15.0, type=click.FloatRange(1, 60))
def inspect_cmd(url, timeout):
    """Check a public source page, its authorship and linked WeChat records."""
    try:
        p = inspect_page(url, fetch(url, timeout))
        output({k: p[k] for k in ('title', 'author_pages', 'site_date', 'original_links')} | {'body_chars': len(p['body']), 'visible_chars': len(p['visible_text'])})
    except SourceProblem as exc:
        raise click.ClickException(f'{exc.code}: {exc}') from exc


@sources.command('edition')
@click.argument('url')
@click.option('--account', required=True, type=click.Choice(ACCOUNTS))
@click.option('--timeout', default=15.0, type=click.FloatRange(1, 60))
@click.pass_context
def edition_cmd(ctx, url, account, timeout):
    """Save a new independently published, signed, exact-title edition."""
    try:
        output(capture_edition(ctx.obj['batch'], account, url, timeout))
    except SourceProblem as exc:
        raise click.ClickException(f'{exc.code}: {exc}') from exc


@sources.command('references')
@click.option('--input', 'input_file', type=click.Path(exists=True, path_type=Path), required=True)
@click.option('--timeout', default=15.0, type=click.FloatRange(1, 60))
@click.pass_context
def references_cmd(ctx, input_file, timeout):
    """Verify the original links on independent publisher pages, without contacting WeChat."""
    batch = ctx.obj['batch']
    totals = {'saved': 0, 'already_present': 0, 'unconfirmed': 0, 'unavailable': 0}
    blocked = set()
    for line in input_file.read_text(encoding='utf-8-sig').splitlines():
        if not line.strip():
            continue
        lead = json.loads(line)
        account = next((k for k, v in IDENTITIES.items() if v[0] == lead['account']), None)
        original = official_identity(lead['url'])
        if not account or not original or parse_qs(urlsplit(original).query).get('__biz') != [IDENTITIES[account][1]]:
            raise click.ClickException('候选微信链接与账号标识不符')
        url = lead['evidence_url']
        dest = batch / 'sources' / account / 'public-index' / 'cli-references' / (fingerprint((original + '\n' + url).encode())[:24] + '.json')
        if dest.exists():
            totals['already_present'] += 1
            continue
        host = validate_url(url)
        if host in blocked:
            totals['unavailable'] += 1
            continue
        try:
            page = inspect_page(url, fetch(url, timeout))
            if original not in page['original_links']:
                totals['unconfirmed'] += 1
                continue
            record = {'status': 'publisher_link_verified', 'account': lead['account'], 'source_url': url, 'source_page_title': page['title'],
                      'linked_official_url': original, 'official_body_saved': False, 'official_date_verified': False,
                      'source_page_date': page.get('site_date', ''), 'source_page_byline': page.get('visible_author', ''),
                      'account_match_basis': '实际链接账号标识与此前微信原文一致',
                      'link_evidence': [a for a in page.get('link_evidence', []) if a['url'] == original],
                      'checked_at': datetime.now(timezone.utc).isoformat()}
            atomic_new(dest, (json.dumps(record, ensure_ascii=False, indent=2) + '\n').encode(), accept_existing=True)
            totals['saved'] += 1
            output({'status': record['status'], 'title': record['source_page_title'], 'receipt': str(dest)})
        except SourceProblem as exc:
            if exc.code == 'restricted':
                blocked.add(host)
            totals['unavailable'] += 1
            output({'status': exc.code, 'source_url': url, 'error': str(exc)})
        time.sleep(1)
    output({'mode': 'independent_reference', 'new_wechat_bodies': 0, **totals})


from cli_anything.wechat_public.author_catalog_cli import catalog

sources.add_command(catalog)
