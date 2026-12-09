"""Unauthenticated reader for official public WeChat article HTML.

The HTMLParser approach follows the workspace's wanwuhui article.py reader;
no client data, cookies, browser automation or verification bypass is used.
"""
from datetime import datetime, timezone
from html.parser import HTMLParser
import re
from urllib.parse import urlsplit, parse_qs, urlencode, urlunsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import URLError, HTTPError

class PublicWebError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code

def _validate(url):
    p = urlsplit(url)
    if p.scheme != 'https' or p.hostname != 'mp.weixin.qq.com' or p.username or p.password or p.port not in (None,443):
        raise PublicWebError('invalid_url', '仅允许无凭据的官方 mp.weixin.qq.com HTTPS 链接')
    return url

class _Redirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _validate(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)

VOID={'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}
BLOCK={'p','section','li','h1','h2','h3','h4','div','tr','blockquote','br'}
class _Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack=[]; self.body=[]; self.title=[]; self.author=[]; self.qr_author=[]; self.date=[]; self.outside=[]; self.og={}; self.canonical=''; self.scripts=[]
    def handle_starttag(self, tag, attrs):
        a=dict(attrs); role=self.stack[-1][1] if self.stack else 'outside'
        if tag in ('script','style','template','noscript') or role=='hidden': role='hidden'
        elif a.get('id')=='js_content': role='body'
        elif 'hidden' in a or re.search(r'display\s*:\s*none',a.get('style') or '',re.I): role='hidden'
        elif a.get('id')=='activity-name': role='title'
        elif a.get('id')=='js_name': role='author'
        elif a.get('id')=='js_profile_qrcode_name': role='qr_author'
        elif a.get('id') in ('publish_time','js_publish_time'): role='date'
        if tag=='meta' and (a.get('property') or a.get('name')) in ('og:title','og:url'): self.og[a.get('property') or a.get('name')]=a.get('content','')
        if tag=='link' and 'canonical' in (a.get('rel') or '').lower().split():self.canonical=a.get('href','')
        if role=='body' and tag in BLOCK:self.body.append('\n')
        if tag not in VOID:self.stack.append((tag,role))
    def handle_endtag(self,tag):
        for i in range(len(self.stack)-1,-1,-1):
            if self.stack[i][0]==tag:
                if self.stack[i][1]=='body' and tag in BLOCK:self.body.append('\n')
                del self.stack[i:];break
    def handle_data(self,data):
        role=self.stack[-1][1] if self.stack else 'outside'
        if self.stack and self.stack[-1][0]=='script':self.scripts.append(data)
        if role!='hidden':getattr(self,role).append(data)

def parse_article(html, url=None):
    if url:_validate(url)
    if isinstance(html,bytes):html=html.decode('utf-8-sig',errors='replace')
    if not isinstance(html,str):raise PublicWebError('parse','HTML 必须为文本或字节')
    page=_Page();page.feed(html)
    body='\n'.join(' '.join(line.split()) for line in ''.join(page.body).splitlines() if line.strip())
    outside=' '.join(' '.join(page.outside).split())
    if re.search(r'环境异常|完成验证|安全验证|访问过于频繁|操作过于频繁|请输入验证码|verify you are human',outside,re.I):
        raise PublicWebError('challenge','公开页面要求验证或访问受限')
    paid=r'本文[为為]付[费費]|可[试試][读讀]\s*\d{1,3}\s*[%％]|微信豆[读讀]全文|付[费費].{0,12}[阅閱][读讀]|以下[内內容容]{2}需付[费費]'
    if re.search(paid,outside+'\n'+body[:140]+'\n'+body[-200:]):raise PublicWebError('paid','正文需要付费，停止读取')
    title=' '.join(''.join(page.title).split()) or page.og.get('og:title','').strip()
    author=' '.join(''.join(page.author).split()) or ' '.join(''.join(page.qr_author).split())
    if not title or not body:raise PublicWebError('parse','页面缺少标题或 js_content 正文')
    match=re.search(r'(?:\bvar\s+|\blet\s+|\bconst\s+)?\bct\s*=\s*[\"\']?(\d{9,10})\b','\n'.join(page.scripts))
    published=datetime.fromtimestamp(int(match.group(1)),timezone.utc).isoformat() if match else ''
    # A plain date/time in an HTML element lacks a guaranteed timezone; preserve as text.
    if not published:published=' '.join(''.join(page.date).split())
    candidates=[page.canonical,page.og.get('og:url',''),url or '']; official=[]
    for candidate in candidates:
        if not candidate:continue
        try:_validate(candidate)
        except (PublicWebError,ValueError):continue
        parts=urlsplit(candidate); query=parse_qs(parts.query)
        safe=[(k,query[k][0]) for k in ('__biz','mid','idx','sn') if query.get(k)]
        official.append((urlunsplit(('https','mp.weixin.qq.com',parts.path,urlencode(safe),'')),dict(safe)))
    for field in ('__biz','mid','idx','sn'):
        values={identity[field] for _,identity in official if identity.get(field)}
        if len(values)>1:raise PublicWebError('parse','官方链接与页面 canonical 身份冲突')
    canonical,source_id=next((x for x in official if all(k in x[1] for k in ('__biz','mid','idx','sn'))),next((x for x in official if all(k in x[1] for k in ('__biz','mid','idx'))),official[0] if official else ('',{})))
    return {'status':'body_available','title':title,'author':author,'published_at':published,'url':canonical, 'text':body,'source_id':source_id}

def fetch_article(url, timeout=20):
    _validate(url)
    try:
        with build_opener(_Redirect()).open(Request(url,headers={'Accept':'text/html'}),timeout=timeout) as response:
            _validate(response.geturl()); data=response.read(12_000_001)
            if len(data)>12_000_000:raise PublicWebError('parse','页面超过大小限制')
            return parse_article(data,response.geturl())
    except PublicWebError:raise
    except HTTPError as e:
        if e.code in (401,403,429):raise PublicWebError('challenge',f'公开请求受限 HTTP {e.code}') from e
        raise PublicWebError('network',f'HTTP {e.code}') from e
    except (URLError,TimeoutError,OSError) as e:raise PublicWebError('network',str(e)) from e
