"""Extract visible citation evidence from already-fetched public chwang HTML.

Accepts the sanitized BeautifulSoup returned by public_sources_cli.fetch;
never performs network requests, reads scripts, or establishes WeChat authorship.
"""
import re
from bs4 import NavigableString, Tag
from urllib.parse import urlsplit,parse_qs,urlencode


def _wechat_url(raw):
    try:
        p=urlsplit(raw)
        if p.scheme not in ('http','https') or p.hostname!='mp.weixin.qq.com' or p.username or p.password or p.port not in (None,80,443):return None
        if re.fullmatch(r'/s/[\w-]{10,100}',p.path):return 'https://mp.weixin.qq.com'+p.path
        q=parse_qs(p.query)
        if p.path!='/s' or not all(len(q.get(k,[]))==1 for k in ('__biz','mid','idx','sn')):return None
        if not q['mid'][0].isdigit() or not q['idx'][0].isdigit() or not re.fullmatch(r'[0-9a-fA-F]{32}',q['sn'][0]):return None
        return 'https://mp.weixin.qq.com/s?'+urlencode([(k,q[k][0]) for k in ('__biz','mid','idx','sn')])
    except ValueError:return None


def _body_text(node):
    if not node:return ''
    blocks={'p','div','section','h1','h2','h3','h4','li','blockquote','tr','br'}
    result=[]
    def walk(n):
        if isinstance(n,NavigableString):result.append(str(n));return
        if not isinstance(n,Tag):return
        if n.name in blocks:result.append('\n')
        for child in n.children:walk(child)
        if n.name in blocks:result.append('\n')
    walk(node)
    return '\n'.join(' '.join(line.split()) for line in ''.join(result).splitlines() if line.strip())


def read_citation(soup,url):
    """Return publisher-visible metadata and normalized explicitly linked WeChat IDs.

    `soup` must come from public_sources_cli.fetch (which removes hidden/script
    content and checks restrictions). `site_date` is literal site display and
    `site_published_utc` is the bytedance metadata if present; neither is a
    verified WeChat publication time. `source_notes` are context, not bylines.
    """
    p=urlsplit(url)
    if p.scheme!='https' or p.hostname!='www.chwang.com' or p.username or p.password:raise ValueError('not an official chwang HTTPS page')
    def text(node):return node.get_text(' ',strip=True) if node else ''
    heading=soup.select_one('.chw-articleDetail__title') or soup.select_one('h1')
    region=soup.select_one('.chw-articleDetail__content .chw-vHtmlOwn') or soup.select_one('.chw-vHtmlOwn')
    author_node=soup.select_one('.chw-articleDetail__author, .chw-entry__author')
    date=soup.select_one('.chw-articleDetail__time, .chw-entry__time')
    date_meta=soup.find('meta',attrs={'property':'bytedance:published_time'})
    references=[];notes=[]
    for anchor in soup.select('a[href]'):
        dest=_wechat_url(anchor.get('href',''))
        if not dest:continue
        label=text(anchor)
        if not (region and anchor in region.descendants) and not ('original' in anchor.get('class',[]) or '原文' in label):continue
        context=text(anchor.parent)
        if len(context)>500:context=label
        references.append({'url':dest,'label':label,'source_note':context,'source_href_scheme':urlsplit(anchor['href']).scheme})
        if context and context not in notes:notes.append(context)
    return {'title':text(heading),'visible_author':text(author_node),'site_date':text(date),
            'site_published_utc':date_meta.get('content','') if date_meta else '',
            'body':_body_text(region),
            'source_notes':notes,'original_links':sorted(set(x['url'] for x in references)),
            'link_evidence':references}
