from pathlib import Path
import json,re,difflib
p=Path(__file__).resolve().parent;t=json.loads((p/'timing.json').read_text(encoding='utf8'));d=json.loads((p/'narration.asr.json').read_text(encoding='utf8'));asr=''.join(d['tokens']);times=d['timestamps'];plan=json.loads((p/'plan.json').read_text(encoding='utf8'));lines=[z for s in plan['scenes'] for z in s['lines']];clean=lambda s:''.join(c for c in s if c.isalnum());full=''.join(clean(s) for s in lines);m=difflib.SequenceMatcher(None,full,asr,autojunk=False);mp={}
for a,b,n in m.get_matching_blocks():
 for i in range(n):mp[a+i]=b+i
out=[];offset=0
for li,(line,scene) in enumerate(zip(lines,t['scenes'])):
 chunks=re.findall(r'[^，。！？、；]+[，。！？、；]?',line);merged=[]
 for c in chunks:
  if merged and len(merged[-1])+len(c)<=12 and merged[-1][-1:] in '、':merged[-1]+=c
  else:merged.append(c)
 pieces=[]
 for c in merged:
  if len(c)>16:pieces.extend([c[:len(c)//2],c[len(c)//2:]])
  else:pieces.append(c)
 pos=0;starts=[]
 for c in pieces:
  anchor=offset+pos;opts=[(abs(k-anchor),v) for k,v in mp.items() if anchor<=k<anchor+max(1,len(clean(c)))];idx=min(opts)[1] if opts else None;st=float(times[idx]) if idx is not None and idx<len(times) else scene['start']+(scene['end']-scene['start'])*pos/max(1,len(clean(line)));starts.append(max(scene['start'],min(scene['end']-.02,st)));pos+=len(clean(c))
 starts[0]=max(scene['start'],t['cues'][li]['start']);starts=[max(starts[i-1]+.02,x) if i else x for i,x in enumerate(starts)]
 for i,c in enumerate(pieces):out.append({'start':round(starts[i],3),'end':round(starts[i+1] if i+1<len(starts) else min(scene['end'],t['cues'][li]['end']),3),'text':c})
 offset+=len(clean(line))
(p/'subtitle-align.json').write_text(json.dumps({'narrationSHA256':t['narrationSHA256'],'cues':out},ensure_ascii=False,indent=2),encoding='utf8');print('ratio',round(m.ratio(),3),'cues',len(out))
