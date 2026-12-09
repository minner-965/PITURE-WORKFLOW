"""Word-safe Chinese captions, split against existing dry-take timestamps."""
from pathlib import Path
import json, re, subprocess, sys

KIT=Path(__file__).resolve().parent
NODE=KIT/'runtime/node/bin/node.exe'
SCRIPT=KIT.parents[1]/'.agents/skills/wanwuhui-science-video/scripts'
CHRONICLE=KIT.parent/'work/account-series/chronicle'
for path in (SCRIPT,CHRONICLE,KIT.parent/'work/revision-tools/pylib'):
    sys.path.insert(0,str(path))
from production import align,characters
from science_history import read,save,digest


def tokenize(texts):
    js="const x=JSON.parse(require('fs').readFileSync(0,'utf8'));const s=new Intl.Segmenter('zh',{granularity:'word'});process.stdout.write(JSON.stringify(x.map(t=>Array.from(s.segment(t),z=>z.segment))));"
    result=subprocess.run([str(NODE),'-e',js],input=json.dumps(texts,ensure_ascii=False),capture_output=True,text=True,encoding='utf8',check=True)
    return json.loads(result.stdout)


def protect(text,tokens):
    forbidden=set()
    for m in re.finditer(r'万物荟|香港|跨境电商|保健食品|保健品|硬胶囊|直播|一款|检查证书|[A-Za-z0-9]+(?:[.%-][A-Za-z0-9]+)*',text): forbidden.update(range(m.start()+1,m.end()))
    merged=[];offset=0
    for token in tokens:
        if merged and offset in forbidden: merged[-1]+=token
        else: merged.append(token)
        offset+=len(token)
    if ''.join(merged)!=text: raise ValueError('中文分词未能保留原文')
    return merged


def wrap(text,limit=13,tokens=None):
    tokens=protect(text,tokens if tokens is not None else tokenize([text])[0])
    # Punctuation belongs to the preceding word, never a line of its own.
    grouped=[]
    for token in tokens:
        if grouped and re.fullmatch(r"[，。；！？、：,.!?;:]+",token): grouped[-1]+=token
        else: grouped.append(token)
    from functools import lru_cache
    @lru_cache(None)
    def best(i):
        if i==len(grouped):return (0,[])
        winner=None;part=''
        for j in range(i,len(grouped)):
            part+=grouped[j]
            if len(part)>limit:break
            score,rest=best(j+1)
            if rest is None:continue
            clean=len(re.sub(r"[，。；！？、：,.!?;:]",'',part))
            cost=100+(10-clean)**2+(80 if clean<3 else 0)
            if part[-1] in '。！？；，':cost-=12
            candidate=(score+cost,[part]+rest)
            if winner is None or candidate[0]<winner[0]:winner=candidate
        return winner if winner is not None else (float('inf'),None)
    _,result=best(0)
    if result is None:raise ValueError('中文词语超出字幕安全宽度：'+text)
    return result



def prepare(ep,plan,timing):
    ep=Path(ep); original=timing['cues']; textlist=[c['text'] for c in original]
    tokenlists=tokenize(textlist); lines=[line for scene in plan['scenes'] for line in scene['lines']]
    if ''.join(textlist)!=''.join(lines): raise ValueError('字幕与干声原稿不一致')
    offsets=[];n=0
    for line in lines:offsets.append(n);n+=len(line)
    cue_offsets=[];n=0
    for cue in original:cue_offsets.append(n);n+=len(cue['text'])
    cache={}; result=[]
    for cue,offset,tokens in zip(original,cue_offsets,tokenlists,strict=True):
        wrapped=wrap(cue['text'],tokens=tokens)
        if len(wrapped)<=2: result.append(cue.copy());continue
        index=next((i for i,start in enumerate(offsets) if start<=offset<start+len(lines[i])),None)
        if index is None or offset+len(cue['text'])>offsets[index]+len(lines[index]):
            raise ValueError('跨录音段字幕无法安全按字音拆分')
        if index not in cache:
            path=ep/'takes'/f'{index+1:02d}.asr.json'
            if not path.is_file():raise ValueError('缺少干声逐字识别时间：'+str(path))
            times=align([lines[index]],read(path))
            first=next((c for c,o in zip(original,cue_offsets,strict=True) if o==offsets[index]),None)
            if first is None: raise ValueError('无法找到干声录音段起点')
            cache[index]=(times,float(first['start'])-float(times[0]))
        times,origin=cache[index]
        # Split at an existing phrase boundary when possible, keeping both
        # resulting screens within two word-safe lines and avoiding orphan screens.
        words=protect(cue['text'],tokens); candidates=[]
        for k in range(1,len(words)):
            left=''.join(words[:k]);right=''.join(words[k:])
            if not characters(left) or not characters(right):continue
            try:
                if len(wrap(left,tokens=words[:k]))>2 or len(wrap(right,tokens=words[k:]))>2:continue
            except ValueError:continue
            position=len(characters(lines[index][:offset-offsets[index]+len(left)]))
            if position>=len(times):continue
            split=float(times[position])+origin-.045
            if split-float(cue['start'])<1 or float(cue['end'])-split<1:continue
            punctuation=left[-1] in '。！？；，、：'
            candidates.append((0 if punctuation else 1,abs(len(characters(left))-len(characters(right))),left,right))
        if candidates:
            _,_,left,right=min(candidates);parts=[left,right]
        else:
            parts=[]
            if len(wrapped)%2:parts.append(wrapped[0]);wrapped=wrapped[1:]
            parts.extend(''.join(wrapped[i:i+2]) for i in range(0,len(wrapped),2))
        bounds=[float(cue['start'])];cursor=offset-offsets[index]
        for part in parts[:-1]:
            cursor+=len(part);char_index=len(characters(lines[index][:cursor]))
            if char_index>=len(times):raise ValueError('字幕切分超过干声逐字时间')
            point=float(times[char_index])+origin-.045
            if point-bounds[-1]<1 or cue['end']-point<1:raise ValueError('干声逐字时间不足以拆出不少于一秒的字幕屏')
            bounds.append(point)
        for part,start,end in zip(parts,bounds,bounds[1:]+[float(cue['end'])],strict=True):
            result.append(dict(start=round(start,4),end=round(end,4),text=part))
    if ''.join(x['text'] for x in result)!=''.join(lines):raise ValueError('拆分后的字幕未保留全部口播原文')
    return dict(timing,cues=result,aligned=True)
