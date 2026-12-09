"""Import a saved profile snapshot only. No UIA, network, screenshots or URL access."""
import argparse, json, os, re, sys, tempfile, zipfile
from datetime import date
from pathlib import Path
from sync_reader import ACCOUNTS, infer

ROOT=Path(__file__).resolve().parent
DATE=re.compile(r'^(?:今天|昨天|前天|(?:星期|周)[一二三四五六日天]|(?:\d{4}年)?\d{1,2}月\d{1,2}日?|\d{4}-\d{1,2}-\d{1,2})$')
READ=re.compile(r'^(?:(?:阅读|閱讀|阅读量|閱讀量|浏览|瀏覽|浏览量|瀏覽量)\s*[:：]?\s*[\d.,]+(?:万|萬|亿|億)?\+?(?:\s*(?:点赞|點讚|按讚|赞|讚)\s*[\d.,]+(?:万|萬|亿|億)?\+?)?|[\d.,]+(?:万|萬|亿|億)?\+?\s*(?:阅读|閱讀|阅读量|閱讀量|浏览|瀏覽))$')
TAIL={'已无更多消息','没有更多了','没有更多文章','已到底部','已读到微信列表末端，没有更多文章'}
NAV={'正在加载...','正在加載...','加载中','加載中','返回','关闭','更多','文章','全部','消息','公众号','历史消息','发消息','关注','已关注','置顶','评论','留言','赞','分享','阅读原文'}

def prop(n,key):
    p=n.get('Properties') or {};v=p.get(str(key),{});return v.get('Value') if isinstance(v,dict) else None

def children(n):
    x=n.get('Children',[])
    if not isinstance(x,list) or any(not isinstance(c,dict) for c in x):raise ValueError('快照节点 Children 格式不受支持')
    return x

def all_nodes(node):
    yield node
    for child in children(node):yield from all_nodes(child)

def locate(root):
    # Match only a Document (50030) or the named app subtree contained within one.
    docs=[n for n in all_nodes(root) if prop(n,30003)==50030]
    matches=[]
    for doc in docs:
        apps=[n for n in all_nodes(doc) if str(prop(n,30011) or '')=='app']
        matches.extend(apps)
    if len(matches)!=1:raise ValueError('未找到唯一 Document 内 AutomationId=app 的节点；请检查目标快照结构')
    return matches[0]

def value(n):
    v=prop(n,30005)
    return re.sub(r'\s+',' ',v).strip() if isinstance(v,str) else ''

def kind(s):
    if not s:return 'empty'
    if s in TAIL:return 'tail'
    if DATE.fullmatch(s):return 'date'
    if READ.fullmatch(s):return 'read'
    if s in NAV or re.fullmatch(r'(?:评论|留言|点赞)\s*\d*',s):return 'nav'
    if s.startswith(('评论 ','留言 ','精彩留言','写留言')):return 'comment'
    return 'title'

def textleaves(n):
    # Read leaf names only: parent accessible labels often repeat their children.
    ch=children(n)
    if not ch:
        s=value(n)
        if s:yield s
    else:
        for c in ch:yield from textleaves(c)

def events(node):
    """If one bounded card contains title and date, treat it as an atomic item.
    Date headings and unrelated lists remain a stream, in native child order.
    """
    def walk(n):
        name=value(n)
        if name in ('置顶','评论','留言','精彩留言') or name.startswith(('置顶 ','评论 ','留言 ')):return
        ch=children(n)
        if not ch:
            s=value(n)
            if s:yield ('token',s)
            return
        vals=list(textleaves(n)); ks=[kind(x) for x in vals]
        if len(vals)<=8 and '置顶' in vals and ks.count('title')==1:return
        # A card has precisely one title and date; do not collapse a large section.
        if len(vals)<=8 and ks.count('title')==1 and ks.count('date')==1 and not any(k in ks for k in ('tail','comment')):
            yield ('card',(vals[ks.index('title')],vals[ks.index('date')],next((v for v,k in zip(vals,ks) if k=='read'),None)))
            return
        for c in ch:yield from walk(c)
    yield from walk(node)

def parse(app,anchor,account):
    current=None;pending=[];records=[];last=anchor;tail=False;issues=[];started=False
    def emit(title,label,views=None):
        nonlocal last
        if not label:issues.append('有标题缺日期');return
        dt,err=infer(label,anchor,last)
        if err or not dt:issues.append('日期不明确或违反倒序');return
        last=dt
        records.append({'title':title,'date_label':label,'published_date':dt.isoformat(),'order':len(records)+1,**({'read_count':views} if views else {})})
    for typ,v in events(app):
        if typ=='card':
            started=True
            title,label,views=v
            if title==account:continue
            if pending:issues.append('独立卡片前有未配对标题');pending.clear()
            emit(title,label,views);current=label
            continue
        s=v;k=kind(s)
        if s==account or k in ('empty','nav'):continue
        if k=='comment':continue
        if k=='tail':tail=True;break
        if k=='date':
            started=True
            if pending:
                for title,views in pending:emit(title,s,views)
                pending=[]
            current=s
        elif k=='title':
            if current:emit(s,current)
            elif started:pending.append([s,None])
        elif k=='read':
            if pending:pending[-1][1]=s
            elif records:records[-1]['read_count']=s
            else:issues.append('阅读量没有对应标题')
    if pending:issues.append('有标题缺日期')
    if issues:raise ValueError('；'.join(dict.fromkeys(issues)))
    if not records:raise ValueError('未解析到文章')
    return records,tail

def load(path):
    if not zipfile.is_zipfile(path):raise ValueError('输入不是 .a11ytest ZIP')
    with zipfile.ZipFile(path) as z:
        names=z.namelist()
        if names.count('el.snapshot')!=1:raise ValueError('ZIP 缺少唯一 el.snapshot')
        info=z.getinfo('el.snapshot')
        if info.file_size>200*1024*1024:raise ValueError('快照超过 200 MiB 限额')
        return json.loads(z.read(info).decode('utf-8-sig'))

def run(snapshot,slug,dry=False):
    target=ROOT/'reader'/slug/'list.json';old=json.loads(target.read_text(encoding='utf-8-sig'))
    account=ACCOUNTS[slug]
    if old.get('account')!=account:raise ValueError('既有列表账号不匹配')
    anchor=date.fromisoformat(old['as_of']);olditems=old.get('items',[])
    if not olditems:raise ValueError('缺少既有首屏作为核验依据')
    app=locate(load(snapshot))
    if not any(value(n)==account for n in all_nodes(app)):raise ValueError('目标 app 子树未显示所选账号名')
    rows,tail=parse(app,anchor,account)
    # An exact first-screen prefix is mandatory, not a coincidental subsequence.
    minimum=min(3,len(olditems))
    if len(rows)<minimum or any(str(rows[i]['title'])!=str(olditems[i].get('title','')).strip() for i in range(minimum)):
        raise ValueError(f'首屏前 {minimum} 篇标题及次序不匹配')
    # Compare all available common prefix, rejecting losses from previously observed list.
    for i,oldrow in enumerate(olditems):
        if i>=len(rows) or rows[i]['title']!=str(oldrow.get('title','')).strip():raise ValueError('未覆盖既有列表的完整标题序列')
    bound=any(r['published_date'].startswith('2024-') for r in rows)
    if not (bound or tail):raise ValueError('尚未观察到 2024 边界或明确尾标')
    result={'account':account,'as_of':old['as_of'],'source':'微信已关注公众号的文章页；离线可访问性快照导入','items':rows,'continuous':True,'snapshots':1,'complete':True,'end_reason':'连续列表已读到2025年以前' if bound else '已无更多消息','earliest':rows[-1]['date_label'],'verification':{'matched_existing_prefix':len(olditems),'boundary':'2024' if bound else '明确尾标','scope':'单个 Document 内 app 子树；连续性仅由已保存快照内节点序列支持，虚拟化不可由导入器证明'}}
    summary={'account':account,'count':len(rows),'matched_prefix':len(olditems),'first':rows[0]['title'],'last_date':rows[-1]['published_date'],'boundary':result['verification']['boundary'],'dry_run':dry,'virtualization_warning':'需在界面核实列表已完整加载；快照本身不能证明未虚拟化缺项'}
    if not dry:
        with tempfile.NamedTemporaryFile('w',encoding='utf8',dir=target.parent,prefix='.profile-',suffix='.tmp',delete=False) as f:
            json.dump(result,f,ensure_ascii=False,indent=2);f.write('\n');temp=Path(f.name)
        try:os.replace(temp,target)
        finally:temp.unlink(missing_ok=True)
    return summary

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('snapshot',type=Path);p.add_argument('slug',choices=ACCOUNTS);p.add_argument('--dry-run',action='store_true');a=p.parse_args()
    try:print(json.dumps(run(a.snapshot,a.slug,a.dry_run),ensure_ascii=False,indent=2))
    except (OSError,ValueError,KeyError,TypeError,zipfile.BadZipFile,RecursionError) as e:print('未导入：'+str(e),file=sys.stderr);sys.exit(1)
if __name__=='__main__':main()
