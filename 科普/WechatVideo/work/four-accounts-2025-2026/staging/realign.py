import json,re,subprocess,sys,os
from pathlib import Path
from difflib import SequenceMatcher
import numpy as np
p=Path(r'F:\codex\WechatVideo\work\four-accounts-2025-2026\staging\analysis-2247484048-1');t=json.loads((p/'timing.json').read_text(encoding='utf8'));ff=Path(r'F:\codex\WechatVideo\work\hyperframes-tools\ffmpeg\bin\ffmpeg.exe');py=Path(r'F:\codex\WechatVideo\_kit\runtime\python\python.exe');check=Path(r'F:\codex\WechatVideo\work\account-series\chronicle\check_speech.py')
for i,c in enumerate(t['cues'],1):
 subprocess.run([str(ff),'-v','error','-y','-ss',str(max(0,c['start']-.05)),'-to',str(min(t['duration'],c['end']+.05)),'-i',str(p/'成片.mp4'),'-vn','-ac','1','-ar','16000',str(p/f'mix-{i:02}.wav')],check=True)
e=dict(os.environ,PYTHONPATH=r'F:\codex\WechatVideo\work\revision-tools\pylib');subprocess.run([str(py),'-X','utf8',str(check),*[str(p/f'mix-{i:02}.wav') for i in range(1,10)]],env=e,check=True)
groups=[['包邮订单，','成本怎么算？'],['二零二五年七月，','一场进口商品促销','提出零门槛免邮。'],['当时需要领券，','而且只有符合条件的商品','才能使用。'],['包邮不等于物流没有成本，','先核对费用由谁承担。'],['再把产品、物流和促销补贴','放进同一张单件成本表。'],['分别试算不同订单量，','核对每件的利润空间。'],['准备打样前，','确认产品规格和预计订单量，','再核对成本、物流费','和能接受的利润范围。'],['做保健食品的老板，','带上目标配方、剂型','和计划做多少瓶。'],['我们香港工厂','提供香港全流程代工，','可对接配方、打样、生产及包装。']]
def chars(s):return ''.join(re.findall(r'[\u3400-\u9fffA-Za-z0-9]',s))
def stamp(t):
 n=round(t*1000);return f'{n//3600000:02}:{n//60000%60:02}:{n//1000%60:02},{n%1000:03}'
out=[];report=[]
for i,(c,chunks) in enumerate(zip(t['cues'],groups),1):
 assert ''.join(chunks)==c['text'];r=json.loads((p/f'mix-{i:02}.asr.json').read_text(encoding='utf8'));ref=chars(c['text']);tokens=[(z,at) for token,at in zip(r['tokens'],r['timestamps']) for z in chars(token)];got=''.join(x for x,_ in tokens);m={a+j:tokens[b+j][1]-.05 for a,b,n in SequenceMatcher(None,ref,got,autojunk=False).get_matching_blocks() for j in range(n)};assert len(m)/len(ref)>.70,(i,ref,got);ix=sorted(m);times=np.interp(np.arange(len(ref)),ix,[m[j] for j in ix]);bounds=[0];cursor=0
 for ch in chunks[:-1]:cursor+=len(chars(ch));bounds.append(max(bounds[-1]+.05,float(times[cursor])))
 bounds.append(c['end']-c['start'])
 for k,ch in enumerate(chunks):out.append((c['start']+bounds[k],c['start']+bounds[k+1],ch))
 dry=p/f'takes/{i:02}.asr.json';report.append({'line':i,'expected':c['text'],'dry_asr':json.loads(dry.read_text(encoding='utf8'))['text'] if dry.exists() else None,'mix_asr':r['text'],'matched_chars':len(m),'expected_chars':len(ref),'cue_start':c['start'],'cue_end':c['end']})
(p/'字幕自动识别核查.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
(p/'逐句对齐.srt').write_text('\n\n'.join(f'{i}\n{stamp(a)} --> {stamp(b)}\n{s}' for i,(a,b,s) in enumerate(out,1))+'\n',encoding='utf8')
