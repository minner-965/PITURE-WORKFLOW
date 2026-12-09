"""Read a public WeChat page or an HTML export. Keeps source observations local."""
import argparse
from html.parser import HTMLParser
from pathlib import Path
import re
from urllib.parse import urljoin,urlsplit
from urllib.request import Request,urlopen
from urllib.error import URLError

from common import write
from series import public_url

VOID={"area","base","br","col","embed","hr","img","input","link","meta","param","source","track","wbr"}
BLOCK={"p","section","li","h1","h2","h3","h4","div","tr","blockquote","br"}


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack=[];self.body=[];self.outside=[];self.title=[];self.author=[];self.links=[];self.images=[];self.og={}
    def handle_starttag(self,tag,attrs):
        a=dict(attrs);parent=self.stack[-1][1] if self.stack else "outside";role=parent
        if tag in ("script","style","template","noscript") or parent=="hidden" or "hidden" in a or re.search(r"display\s*:\s*none",a.get("style") or "",re.I):role="hidden"
        # Public article HTML can hide js_content until its ordinary browser script sets visibility.
        if a.get("id")=="js_content" and parent!="hidden":role="body"
        if role!="hidden":
            if a.get("id")=="activity-name":role="title"
            if a.get("id") in ("js_name","js_profile_qrcode_name"):role="author"
            if tag=="meta" and a.get("property") in ("og:title","og:url"):self.og[a["property"]]=a.get("content","")
            if tag in BLOCK and role=="body":self.body.append("\n")
            if role=="body" and tag=="a" and a.get("href"):self.links.append(a["href"])
            if role=="body" and tag=="img" and (a.get("data-src") or a.get("src")):self.images.append(a.get("data-src") or a["src"])
        if tag not in VOID:self.stack.append((tag,role))
    def handle_endtag(self,tag):
        for i in range(len(self.stack)-1,-1,-1):
            if self.stack[i][0]==tag:
                if self.stack[i][1]=="body" and tag in BLOCK:self.body.append("\n")
                del self.stack[i:];break
    def handle_data(self,data):
        role=self.stack[-1][1] if self.stack else "outside"
        if role!="hidden":getattr(self,role).append(data)


def extract(html,url):
    p=Page();p.feed(html)
    body="\n".join(" ".join(line.split()) for line in "".join(p.body).splitlines() if line.strip())
    chrome=" ".join(" ".join(p.outside).split())
    title="".join(p.title).strip() or p.og.get("og:title","")
    paid=(r"本文[为為]付[费費]|可[试試][读讀]\s*\d{1,3}\s*[%％]|微信豆[读讀]全文|付[费費][后後](?:可|继续|繼續)?[阅閱][读讀]|"
          r"付[费費](?:继续|繼續)?[阅閱][读讀]全文|以下[内內]容需付[费費]|剩[余餘].{0,8}(?:付[费費]|[购購][买買]).{0,5}(?:[阅閱][读讀]|解[锁鎖])")
    if re.search(paid,chrome) or re.search(paid,body[:140]+"\n"+body[-200:]):status="paid"
    elif not body and re.search("环境异常|完成验证|安全验证|访问过于频繁",chrome):status="access_required"
    elif len(body)<70 or not title:status="needs_review"
    else:status="body_available"
    links=[public_url(urljoin(url or "https://mp.weixin.qq.com",x)) for x in p.links if urlsplit(urljoin(url or "",x)).hostname=="mp.weixin.qq.com"]
    return dict(status=status,source=public_url(url) if url else "",title=title,author="".join(p.author).strip(),
                text=body if status=="body_available" else "",originalCandidates=list(dict.fromkeys(links)),imageCount=len(p.images))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--url",default="");p.add_argument("--html",type=Path);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    if a.html:html=a.html.read_text("utf-8-sig",errors="replace")
    else:
        if urlsplit(a.url).hostname!="mp.weixin.qq.com" or urlsplit(a.url).scheme!="https":p.error("提供微信公开 https 链接或本地 --html")
        try:
            with urlopen(Request(public_url(a.url),headers={"User-Agent":"Mozilla/5.0"}),timeout=25) as r:
                html=r.read(12_000_001)
            if len(html)>12_000_000:raise ValueError("页面过大，请保存原文后再解析")
            html=html.decode("utf8",errors="replace")
        except URLError as e:p.exit(2,"公开页暂不可读，请保留断点："+str(e)+"\n")
    result=extract(html,a.url);write(a.out,result);print(result["status"],result["title"])
