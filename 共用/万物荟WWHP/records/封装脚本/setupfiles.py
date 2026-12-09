from gather import *
import hashlib
asr=(H/'account-series/chronicle/check_speech.py').read_text('utf-8-sig')
s=asr.index('models =');j=asr.index('asr =',s)
(KIT/'scripts/asr_job.py').write_text(asr[:s]+"from where import KIT\nfolder = KIT/'tools/sensevoice'\n"+asr[j:],'utf8')
for name,arg in [('01-初始化','init'),('02-校验全包','verify'),('03-重做第10条','render 10')]:
 (KIT/(name+'.cmd')).write_bytes(('@echo off\r\ncall "%~dp0wwh.cmd" '+arg+'\r\nset "result=%errorlevel%"\r\npause\r\nexit /b %result%\r\n').encode('ascii'))
rec=KIT/'records';rec.mkdir(exist_ok=True)
base=KIT/'factory/work/wanwuhui_1125'
stages=[('new',str(i).zfill(2)) for i in range(7,13)]
refs=[]
for area,code in stages:
 info=json.loads((base/area/code/'delivery.json').read_text('utf8')); name=Path(info['file']).name
 mov=next((KIT/'factory/outputs').rglob(name)); item={k:info[k] for k in ['frames','seconds','captions','true_peak_dbtp','integrated_lufs','voice','profile','tempo','last_line_correlation'] if k in info}
 refs.append(dict(code=code,path=mov.relative_to(KIT).as_posix(),sha256=hashlib.sha256(mov.read_bytes()).hexdigest(),**item))
(rec/'reference.json').write_text(json.dumps(refs,ensure_ascii=False,indent=2),'utf8')
allrel=[]
for p in (KIT/'factory/outputs').rglob('*.mp4'):
 if p.name[:2].isdigit():allrel.append(dict(code=p.name[:2],path=p.relative_to(KIT).as_posix(),sha256=hashlib.sha256(p.read_bytes()).hexdigest()))
allrel.sort(key=lambda r: ('08'==r['code'] and ('排版' not in r['path'] and '优化' not in r['path']), r['path'] not in {v['path'] for v in refs},r['path']))
(rec/'releases.json').write_text(json.dumps(allrel,ensure_ascii=False,indent=2),'utf8')
print([(a['code'],a['seconds']) for a in refs])
