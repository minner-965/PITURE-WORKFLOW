"""Plan source intervals jointly across a batch, retaining physical provenance."""
import hashlib, math
from collections import defaultdict

# Reviewed food production only: a generic machine or package is not evidence.
EXCLUDED_TERMS=('包装','条包','封口','封边','封箱','纸盒','纸箱','贴标','标签','旋盖','瓶盖','装箱','装瓶','灌装','制袋','口罩','快递','包材')
FOOD_TERMS=('食品','营养','原料','配料','分料','混料','混粉','配方','压片','胶囊制作','食品加工','食品检测','洁净','风淋','食材')
PACKAGING_CUES=('条包','封口','封边','标签','纸箱','外盒','装箱','撕开','包装版本','盒盖','纸盒')

class FootageShortage(ValueError):
    def __init__(self, film, cue, seconds, owned_only=False):
        self.film,self.cue,self.seconds,self.owned_only=film,cue,seconds,owned_only
        scope='本厂自有食品生产实拍' if owned_only else '经核同类食品生产素材'
        super().__init__(f'素材不足：第{film}条句子「{cue}」缺少{scope} {seconds:.1f}秒，且须避免重复源区间')


def eligible(item):
    """Only reviewed, in-scope food processing evidence can enter the pool."""
    if not item.get('reviewed') or item.get('scope_status') in ('异业','食品用途待核','包装类','AI生成','非工厂场景'):return False
    words=' '.join(str(item.get(k,'')) for k in ('file','description','category'))
    return not any(t in words for t in EXCLUDED_TERMS) and any(t in words for t in FOOD_TERMS)

def missing_visuals(jobs):
    return [{'film':i+1,'text':c['text'],'reason':'包装主体画面不在当前食品生产素材范围'}
            for i,job in enumerate(jobs) for c in job['cues'] if any(t in c['text'] for t in PACKAGING_CUES)]

def _overlap(a,b,intervals):
    return sum(max(0,min(b,y)-max(a,x)) for x,y in intervals)

def plan(jobs, candidates, *, allow_reuse=False, reserved=None):
    """jobs contain total frames, cues and fixed events; intervals use 25fps frames.

    Fixed evidence clips are explicitly exempt from batch-wide sharing costs.
    A physical source may not recur within one film. All other sources prefer
    previously unused original intervals before considering reuse.
    """
    gaps=missing_visuals(jobs)
    if gaps: raise ValueError('存在包装主体画面缺口，须先修改并复审正文或明确补充符合当前范围的画面')
    candidates=[x for x in candidates if eligible(x)]
    if not candidates:
        cue=jobs[0]['cues'][0]['text'] if jobs and jobs[0]['cues'] else ''
        raise FootageShortage(1,cue,min(6.,jobs[0].get('frames',0)/25) if jobs else 0)
    used=defaultdict(list);first_sources=[];result=[]
    for shot in reserved or []:
        parent=shot.get("original_sha256") or shot["key"];offset=float(shot.get("original_offset") or 0);a=(float(shot["trim"])+offset)*25;b=a+float(shot["motion"])*25;used[parent].append((a,b))
    for index,job in enumerate(jobs):
        total=job['frames']; events=sorted(job.get('events',[]),key=lambda x:x['first'])
        if any(e['first']<0 or e['last']>total or e['last']<=e['first'] for e in events):raise ValueError('固定证据镜头范围无效')
        if any(a['last']>b['first'] for a,b in zip(events,events[1:])):raise ValueError('固定证据镜头重叠')
        local=set();film_parents=set();shots=[];cursor=0;previous_group=None
        for event in [*events,{'first':total,'last':total}]:
            while cursor<event['first']:
                remain=event['first']-cursor;best=None
                boundary=job.get('own_only_after',total)
                if cursor<boundary<cursor+remain: remain=boundary-cursor
                active=next((c for c in job['cues'] if c['first']<=cursor<c['last']),None)
                if active is None:raise ValueError('口播字幕时间线不连续')
                cue=active['text'];remain=min(remain,active['last']-cursor)
                # Keep enough genuinely owned footage for company-specific endings.
                owned_available=0
                for own in candidates:
                    if '自有' not in str(own.get('category','')):continue
                    own_parent=own.get('original_sha256') or own['sha256'];own_offset=float(own.get('original_offset',0))*25
                    a=math.ceil(own['start']*25)+own_offset;b=math.floor(own['end']*25)+own_offset
                    owned_available+=max(0,b-a-_overlap(a,b,used[own_parent]))
                needed=max(0,total-max(cursor,job.get('own_only_after',total)))
                needed+=sum(max(0,j['frames']-j.get('own_only_after',j['frames'])) for j in jobs[index+1:])
                reserve_owned=cursor<job.get('own_only_after',total) and owned_available<=needed+750
                for item in candidates:
                    sha=item['sha256']; parent=item.get('original_sha256') or sha; offset=float(item.get('original_offset',0))*25;group=item.get('group','') or parent
                    if sha in local:continue
                    if reserve_owned and '自有' in str(item.get('category','')):continue
                    if cursor>=job.get('own_only_after',total) and '自有' not in str(item.get('category','')):continue
                    description=str(item.get('description',''))
                    if '软糖' in cue and '软糖' not in description:continue
                    soft_sample='软糖' in cue and any(t in cue for t in ('样品','样本','留样'))
                    visible_soft='软糖' in description and any(t in description for t in ('样品','样本','留样','取样','裸','拿起','挑看','单颗','脱模','检查模具'))
                    if soft_sample and not visible_soft:continue
                    future_soft=any('软糖' in c['text'] and any(t in c['text'] for t in ('样品','样本','留样')) and c['first']>=cursor for c in job['cues']) or any(any('软糖' in c['text'] and any(t in c['text'] for t in ('样品','样本','留样')) for c in later['cues']) for later in jobs[index+1:])
                    if visible_soft and future_soft and not soft_sample:continue
                    if any(t in cue for t in ('这锅原料','来料记录')) and any(t in description for t in ('软糖','胶囊')):continue
                    if any(t in cue for t in ('取样','样本','留样')) and not any(t in description for t in ('取样','样本','留样','小样','检测','查看','检查','标记','记录')):continue
                    if any(t in cue for t in ('混料','混合机')) and not any(t in description for t in ('混料','混合','搅拌','工艺罐','取样','样本')):continue
                    lo=math.ceil(item['start']*25);hi=math.floor(item['end']*25)
                    if hi<=lo:continue
                    free=[(lo+offset,hi+offset)]
                    for occupied_start,occupied_end in used[parent]:
                        next_free=[]
                        for left,right in free:
                            if occupied_end<=left or occupied_start>=right:next_free.append((left,right));continue
                            if left<occupied_start:next_free.append((left,occupied_start))
                            if occupied_end<right:next_free.append((occupied_end,right))
                        free=next_free
                    terms=(*item.get('terms',[]),'原料','配料','混料','混合','取样','样本','留样','检测','记录','洁净','软糖','胶囊','生产'); relevance=sum(1 for t in terms if t and t in cue and t in description)
                    if soft_sample: relevance+=10*int(any(t in description for t in ('拿起','手指','挑看','手套','查看'))) + 5*int(any(t in description for t in ('样品','样本','留样','裸','单颗')))
                    windows=[]
                    for left,right in free:
                        first=max(lo,math.ceil(left-offset));last=min(hi,math.floor(right-offset))
                        length=min(remain,150,last-first)
                        if length>=min(remain,25):windows.append((first,length))
                    if allow_reuse and windows and max(n for _,n in windows)<min(remain,150,hi-lo): windows=[]
                    if allow_reuse and not windows:
                        length=min(remain,150,hi-lo)
                        if length>=min(remain,25):windows.append((lo,length))
                    for start,length in windows:
                        shared=_overlap(start+offset,start+offset+length,used[parent]);source_count=len(used[parent]);adjacent=int(bool(group) and group==previous_group)
                        opening=int(cursor==0 and parent in first_sources);jitter=int(hashlib.sha256(f'{index}:{sha}:{start}'.encode()).hexdigest()[:6],16)
                        score=(shared/length,opening,-relevance,adjacent,int(parent in film_parents),source_count,jitter)
                        if best is None or score<best[0]:best=(score,item,start,length)
                if best is None:raise FootageShortage(index+1,cue,remain/25,cursor>=job.get('own_only_after',total))
                if best[0][0] > 0 and not allow_reuse:
                    raise FootageShortage(index+1,cue,remain/25,cursor>=job.get('own_only_after',total))
                _,item,start,length=best;sha=item['sha256'];parent=item.get('original_sha256') or sha;offset=float(item.get('original_offset',0))*25;end=start+length
                shot={'file':item['file'],'sha256':sha,'start':start/25,'end':end/25,'first':cursor,'last':cursor+length,
                      'original_sha256':item.get('original_sha256') or sha,'original_offset':float(item.get('original_offset') or 0)}
                if item.get('label'):shot['label']=item['label']
                if item.get('caption_baseline') is not None:shot['caption_baseline']=item['caption_baseline']
                shots.append(shot);local.add(sha);film_parents.add(parent);used[parent].append((start+offset,end+offset));previous_group=item.get('group','') or parent
                if cursor==0:first_sources.append(parent)
                cursor+=length
            if event['last']>event['first']:
                shots.append(dict(event));cursor=event['last'];previous_group='证书'
        result.append(shots)
    return result
