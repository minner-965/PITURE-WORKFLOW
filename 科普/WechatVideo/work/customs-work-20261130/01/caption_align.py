import json,re,pathlib
from difflib import SequenceMatcher
import numpy as np
p=pathlib.Path(r'F:\codex\WechatVideo\work\customs-work-20261130\01'); t=json.loads((p/'timing.json').read_text('utf8'))
groups=[['先看奶粉罐底。'],['海关十一月二十四日通报，','一款澳版氨基酸全水解','婴幼儿配方奶粉，','一加段的样品检出了','蜡样芽胞杆菌呕吐毒素。'],['生产日期是二零二五年','十二月十日，','再逐位对照屏幕上的批号，','末两位是字母Y和数字一。'],['如果产品信息一致，','请立即停止使用。','请到海关官方通报','核对完整品名。'],['做自有品牌粉剂，','可以带一张批号样签来香港万物荟。','我们工厂做香港全流程代工，','打样时核对喷码，','出货时对照这批的','产品检查证书。']]
def chars(s):return ''.join(re.findall(r'[\u3400-\u9fffA-Za-z0-9]',s))
def stamp(t):
 n=round(t*1000);return f'{n//3600000:02}:{n//60000%60:02}:{n//1000%60:02},{n%1000:03}'
res=[]
for i,(c,chunks) in enumerate(zip(t['cues'],groups)):
 assert ''.join(chunks)==c['text'];r=json.loads((p/f'caption-segment-{i+1}.asr.json').read_text('utf8')); ref=chars(''.join(chunks)).lower();tokens=[(z.lower(),at) for token,at in zip(r['tokens'],r['timestamps']) for z in chars(token)];got=''.join(x for x,_ in tokens);m={a+j:tokens[b+j][1] for a,b,n in SequenceMatcher(None,ref,got,autojunk=False).get_matching_blocks() for j in range(n)};assert len(m)/len(ref)>.7,(i,len(m),len(ref)); ix=sorted(m);times=np.interp(np.arange(len(ref)),ix,[m[j] for j in ix]);bounds=[0];cursor=0
 for ch in chunks[:-1]:cursor+=len(chars(ch));bounds.append(max(bounds[-1]+0.05,float(times[cursor])))
 bounds.append(c['end']-c['start'])
 for k,ch in enumerate(chunks):res.append((c['start']+bounds[k],c['start']+bounds[k+1],ch))
out='\n\n'.join(f'{i}\n{stamp(a)} --> {stamp(b)}\n{s}' for i,(a,b,s) in enumerate(res,1))+'\n';(p/'aligned.srt').write_text(out,'utf8');print(out)
