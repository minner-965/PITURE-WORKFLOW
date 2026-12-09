"""Normalize the public article body, keeping the publication and original source separate."""
from html import unescape
from pathlib import Path
import json
import re

scope=Path(__file__).resolve().parent
series_rules=json.loads((scope/'制作规则.json').read_text('utf-8-sig'))
archive=scope.parent/'正文'
stamp=re.compile(r'\d{4}年\d{1,2}月\d{1,2}日\s+\d{1,2}:\d{2}')
paid_notice=re.compile((scope/'paid-notice.regex').read_text('utf8').strip())

def article_material(post):
    item=post.get('origin') or post
    text=unescape(item['text']).replace('\ufffc','')
    m=stamp.search(text)
    text=text[m.end():] if m else ''
    commercial_markers=post['text']+'\n'+item['text']
    percent=re.search(r'可[试試][读讀]\s*(\d{1,3})\s*[%％]',commercial_markers)
    preview=bool(post.get('access')=='paid' or item.get('access')=='paid' or paid_notice.search(commercial_markers))
    text=re.split(r'(?m)^\s*(?:本人?文为付费|本文为付费|可试读\s*\d|喜欢作者|作者提示[：:]|留言\s*$|作者已设置关注后可以留言|阅读原文\s*$)',text,maxsplit=1)[0]
    rows=[re.sub(r'[ \t\xa0]+',' ',line).strip() for line in text.splitlines()]
    rows=[line for line in dict.fromkeys(rows) if line and line not in ('分享一篇文章。','分享一篇文章','分享文章。','分享一张图片。','分享图片。')]
    if post.get('imageText'):
        rows.extend(post['imageText'].splitlines())
    if post.get('forwardPending') and not post.get('origin'):
        rows=[]
    return dict(title=item['title'],publisher=item.get('publisher') or post['account'],
                url=item['url'],text='\n'.join(rows),forwarded='origin' in post,
                preview=preview,previewPercent=int(percent[1]) if percent else None)

def is_readable(text):
    return len(re.sub(r'[^\w\u3400-\u9fff]','',text)) >= 26

def read(path):
    return json.loads(Path(path).read_text('utf-8-sig'))


RETIRED = '初版已清理'


def produced(row):
    """A removed delivery keeps its place in publication and style history."""
    return bool(row.get('成片')) or row.get('状态') == RETIRED
