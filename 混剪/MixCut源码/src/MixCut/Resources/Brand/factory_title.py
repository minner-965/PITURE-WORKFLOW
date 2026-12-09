"""Natural title line breaks for automatically planned factory films."""
import re

_PHRASES = ('结构化表达', '对应关系', '核对事项', '原料信息', '生产批次', '跨境保健食品', '工厂考察',
            '需求沟通', '资料核对', '打样前', '发需求单时', '如何', '明确', '批次', '样本', '样品',
            '原料', '需求', '工厂', '单据', '细节', '项目', '出货', '跟进', '比选', '追溯', '管理')
_OPEN = '（([《「『【“‘'
_CLOSE = '，。！？；：、,.!?;:）)]》」』】”’'

def title_lines(title):
    if not isinstance(title, str) or not title:
        raise ValueError('标题不能为空')
    if '\n' in title or '\r' in title:
        lines = title.splitlines()
        if len(lines) > 2 or any(not x for x in lines): raise ValueError('标题最多两行且不能为空')
        return lines
    if len(title) <= 7: return [title]
    candidates=[]
    for i in range(1,len(title)):
        if title[i] in _CLOSE or title[i-1] in _OPEN: continue
        if re.match(r'[A-Za-z0-9]',title[i-1]) and re.match(r'[A-Za-z0-9]',title[i]): continue
        if any(match.start() < i < match.end() for w in _PHRASES for match in re.finditer(re.escape(w), title)): continue
        score=abs(i-(len(title)-i))*1.0
        if title[i-1] in _CLOSE: score-=4
        if title[i:].startswith(('如何','怎样','应','先')): score-=3
        if title[:i].endswith(('前','后','时')): score-=2
        candidates.append((score,i))
    if not candidates: return [title]
    _,i=min(candidates)
    return [title[:i],title[i:]]

def restore_auto_lines(request):
    """Reflow legacy auto midpoint splits; keep custom lines intact."""
    title=request['title']; lines=request.get('title_lines') or []
    n=(len(title)+1)//2
    legacy=[title[:n],title[n:]] if n<len(title) else [title]
    if lines == legacy:
        return {**request,'title_lines':title_lines(title)}
    return request
