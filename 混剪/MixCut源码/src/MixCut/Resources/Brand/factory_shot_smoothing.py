"""Safely absorb short factory shots without replay or timeline padding."""
from copy import deepcopy
import math
from factory_product_scope import eligible

FPS=25


def _parent(s):return s.get('original_sha256') or s['sha256']
def _bounds(s):
 o=float(s.get('original_offset') or 0)
 return o+float(s['start']),o+float(s['end'])
def _overlap(a,b,c,d):return a<d-1e-6 and c<b-1e-6


def smooth_shots(shots, cues, registry, occupied=None, min_frames=25, allow_replacement=False, notes=None, segments=None):
    """Return a new timeline, retaining total frames, audio and subtitle timing.

    Registry items contain sha256, start, end, reviewed=true. ``occupied`` maps
    original SHA to parent-second intervals belonging to OTHER films. Only
    neighbors sharing an actual caption may absorb a short shot. All other
    questionable cases raise instead of replaying or silently dropping frames.
    """
    if type(min_frames) is not int or not 1<=min_frames<=250:raise ValueError('短镜阈值无效')
    result=deepcopy(shots); limits={}
    for r in registry:
        if r.get('reviewed') and r.get('sha256'):
            limits.setdefault(r['sha256'],[]).append((float(r['start']),float(r['end'])))
    other=occupied or {}
    def validate_timeline():
        if not result:raise ValueError('空镜头计划')
        for i,s in enumerate(result):
            if s['last']<=s['first'] or (i and result[i-1]['last']!=s['first']):raise ValueError('镜头帧不连续')
    validate_timeline(); first,last=result[0]['first'],result[-1]['last']
    def cue_ids(s):
        return {i for i,c in enumerate(cues) if c['first']<s['last'] and s['first']<c['last'] and str(c.get('text') or '').strip()}
    families=(('混料','混合机','混粉'),('胶囊','胶丸'),
              ('粉料','粉末','粉体'),('检验','检测','实验室'),('洁净','风淋','更衣'))
    def cross_text(left,right):
        start=min(left['first'],right['first']);end=max(left['last'],right['last'])
        if not segments or not any(a<=start and end<=b for a,b in segments):return None
        return ' '.join(str(c.get('text') or '') for c in cues if c['first']<end and start<c['last'])
    def matches(text,item):
        if not text or any(w in text for w in ('证书','认证','软糖','糖浆','凝胶糖果')):return False
        desc=' '.join(str(item.get(x) or '') for x in ('description','category','group'))
        if any(w in desc for w in ('证书','示意')):return False
        if any(w in text for w in ('本厂','本公司','香港万物荟','万物荟工厂')) and (item.get('label') or '万物荟工厂' not in str(item.get('file') or '')):return False
        required=[f for f in families if any(w in text for w in f)]
        if required:return all(any(w in desc for w in family) for family in required)
        # Adjacent generic procurement/checking lines may share a reviewed
        # real production or sampling shot; concrete subjects remain strict.
        return any(w in text for w in ('原料名称','批号','用量','来料信息','项目要求','核对','确认','规格','采购','配方','参考样','样品','剂型','品名')) and any(w in desc for w in ('生产','取样','食品','车间','混料','样品'))
    def free(neighbor,removed,a,b):
        parent=_parent(neighbor); offset=float(neighbor.get('original_offset') or 0); pa,pb=offset+a,offset+b
        if not any(lo<=a+1e-6 and b<=hi+1e-6 for lo,hi in limits.get(neighbor['sha256'],[])):return False
        for x,y in other.get(parent,[]):
            if _overlap(pa,pb,float(x),float(y)):return False
        for item in result:
            if item is neighbor or item is removed or _parent(item)!=parent:continue
            x,y=_bounds(item)
            if _overlap(pa,pb,x,y):return False
        return True
    while True:
        n=next((i for i,s in enumerate(result) if s['last']-s['first']<min_frames),None)
        if n is None:break
        short=result[n];frames=short['last']-short['first'];changed=False
        # Move a cut into adjacent longer shots when the short scene itself has
        # verified unused motion. The two source intervals remain continuous.
        missing=min_frames-frames
        for left in range(missing+1):
            right=missing-left
            if left and (n==0 or result[n-1]['last']-result[n-1]['first']-left<min_frames):continue
            if right and (n+1>=len(result) or result[n+1]['last']-result[n+1]['first']-right<min_frames):continue
            if not (left or right):continue
            compatible=True
            for k,amount in ((n-1,left),(n+1,right)):
                if not amount:continue
                neighbor=result[k]
                if not (cue_ids(short)&cue_ids(neighbor)):
                    text=cross_text(short,neighbor)
                    if not any(matches(text,r) for r in registry if r.get('sha256')==short['sha256'] and r.get('reviewed')):compatible=False;break
            if not compatible:continue
            speed=(float(short['end'])-float(short['start']))/(frames/FPS)
            if not .69-1e-6<=speed<=1.0001:continue
            need=max(0.,(frames+missing)/FPS*.69-(float(short['end'])-float(short['start'])))
            candidates=((need,0.),(0.,need),(need*left/missing,need*right/missing))
            bounds=next(((float(short['start'])-before,float(short['end'])+after)
                         for before,after in candidates
                         if (not before or left) and (not after or right)
                         and float(short['start'])>=before
                         and free(short,None,float(short['start'])-before,float(short['end'])+after)),None)
            if bounds is None:continue
            a,b=bounds
            for k,amount in ((n-1,left),(n+1,right)):
                if not amount:continue
                neighbor=result[k];d=(neighbor['last']-neighbor['first'])/FPS
                ns=(float(neighbor['end'])-float(neighbor['start']))/d
                if not .69-1e-6<=ns<=1.0001:compatible=False;break
            if not compatible:continue
            if left:
                prev=result[n-1];prev['end']-=left/FPS*(float(prev['end'])-float(prev['start']))/((prev['last']-prev['first'])/FPS);prev['last']-=left
            if right:
                nxt=result[n+1];nxt['start']+=right/FPS*(float(nxt['end'])-float(nxt['start']))/((nxt['last']-nxt['first'])/FPS);nxt['first']+=right
            short.update(start=a,end=b,first=short['first']-left,last=short['last']+right)
            changed=True;break
        if changed:
            validate_timeline();continue
        for k in (n-1,n+1):
            if k<0 or k>=len(result):continue
            neighbor=result[k]
            if not (cue_ids(short)&cue_ids(neighbor)):
                text=cross_text(short,neighbor)
                if not any(matches(text,r) for r in registry if r.get('sha256')==neighbor['sha256'] and r.get('reviewed')):continue
            dur=(neighbor['last']-neighbor['first'])/FPS;speed=(float(neighbor['end'])-float(neighbor['start']))/dur
            if not .69-1e-6<=speed<=1.0001:continue
            source_dur=float(neighbor['end'])-float(neighbor['start']);total=dur+frames/FPS
            exact=source_dur/total
            speeds=sorted({speed,*[v for v in (.95,.9,.8,.7,.69,exact) if .69<=v<=speed]},reverse=True)
            for new_speed in speeds:
                delta=total*new_speed-source_dur
                if delta < -1e-6:continue  # do not truncate the existing real scene
                delta=max(0.,delta)
                if k<n:
                    a,b=float(neighbor['start']),float(neighbor['end'])+delta
                    if not free(neighbor,short,a,b):continue
                    neighbor['end']=b;neighbor['last']=short['last']
                else:
                    a,b=float(neighbor['start'])-delta,float(neighbor['end'])
                    if a<0 or not free(neighbor,short,a,b):continue
                    neighbor['start']=a;neighbor['first']=short['first']
                del result[n];changed=True;break
            if changed:break
        if not changed and allow_replacement:
            # A replacement must explicitly match a visible process named in
            # the shared cue; broad phrases alone never authorize substitution.
            for k in (n-1,n+1):
                if k<0 or k>=len(result):continue
                neighbor=result[k];common=cue_ids(short)&cue_ids(neighbor)
                text=' '.join(str(cues[i].get('text') or '') for i in common) if common else cross_text(short,neighbor)
                if not text:continue
                first_frame=min(short['first'],neighbor['first']);last_frame=max(short['last'],neighbor['last']);duration=(last_frame-first_frame)/FPS
                for candidate in registry:
                    if candidate.get('replacement_forbidden') or not eligible(candidate):continue
                    if not matches(text,candidate):continue
                    lo=math.ceil(float(candidate['start'])*FPS);hi=math.floor((float(candidate['end'])-duration)*FPS)
                    for frame in range(lo,hi+1):
                        a=frame/FPS;b=a+duration
                        replacement={'file':candidate['file'],'sha256':candidate['sha256'],'start':a,'end':b,
                                     'first':first_frame,'last':last_frame,
                                     'original_sha256':candidate.get('original_sha256') or candidate['sha256'],
                                     'original_offset':float(candidate.get('original_offset') or 0)}
                        if candidate.get('label'):replacement['label']=candidate['label']
                        parent=_parent(replacement);ra,rb=_bounds(replacement)
                        if any(_overlap(ra,rb,float(x),float(y)) for x,y in other.get(parent,[])):continue
                        if any(_parent(x)==parent and _overlap(ra,rb,*_bounds(x)) for x in result if x is not short and x is not neighbor):continue
                        first_index=min(n,k);result[first_index:max(n,k)+1]=[replacement]
                        if notes is not None:notes.append({'first':first_frame,'last':last_frame,'reason':'相邻短镜改用已核同工序连续源','file':candidate['file'],'sha256':candidate['sha256']})
                        changed=True;break
                    if changed:break
                if changed:break
        if not changed and segments:
            # Redistribute display frames within a local signed segment, while
            # keeping every source interval intact and every shot >= threshold.
            for radius in (2,3):
                lo=max(0,n-radius);hi=min(len(result),n+radius+1);window=result[lo:hi]
                begin=window[0]['first'];end=window[-1]['last']
                if not any(a<=begin and end<=b for a,b in segments):continue
                states={begin:[]}
                for original in window:
                    source=float(original['end'])-float(original['start'])
                    mn=max(min_frames,math.ceil(source*FPS-1e-6));mx=math.floor(source*FPS/.69+1e-6)
                    new={}
                    for pos,lengths in states.items():
                        for duration in range(mn,min(mx,end-pos)+1):
                            stop=pos+duration
                            old_ids=cue_ids(original)
                            trial={'first':pos,'last':stop}
                            new_ids=cue_ids(trial)
                            if any(any(w in str(cues[i].get('text') or '') for w in ('证书','认证')) for i in old_ids-new_ids):continue
                            added=new_ids-old_ids
                            text=' '.join(str(cues[i].get('text') or '') for i in added)
                            if added and not any(matches(text,r) for r in registry if r.get('sha256')==original['sha256'] and r.get('reviewed')):continue
                            if stop not in new:new[stop]=lengths+[duration]
                    states=new
                    if not states:break
                if end not in states:continue
                pos=begin
                for item,duration in zip(window,states[end]):item['first']=pos;pos+=duration;item['last']=pos
                if notes is not None:notes.append({'first':begin,'last':end,'reason':'同已审段内调整相邻镜切点，保持原源区间'})
                changed=True;validate_timeline();break
        if not changed:
            raise ValueError(f"第{n+1}镜（帧{short['first']}–{short['last']}）仅{frames}帧，无法在已核源范围内安全合并；需补镜或调整计划")
        validate_timeline()
    if result[0]['first']!=first or result[-1]['last']!=last:raise AssertionError('合并改变了总帧数')
    return result
