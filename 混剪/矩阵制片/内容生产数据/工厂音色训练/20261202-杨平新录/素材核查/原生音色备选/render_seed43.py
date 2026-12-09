import subprocess,time,json,hashlib
from pathlib import Path
r=Path(r'F:\codex\矩阵制片\内容生产数据\工厂音色训练\20261202-杨平新录\素材核查\原生音色备选');q=Path(r'F:\codex\万物荟\WWHP\tools\q8');text='香港万物荟保健食品工厂会逐项留好记录，说清成分风险。';o=r/'对比拟合-06-原字-seed43.wav';args=[str(q/'runtime/cosyvoice-cli.exe'),'--cpu','--threads','4','--model',str(q/'models/CosyVoice3-2512_Q8_0.gguf'),'--prompt-speech',str(r/'contrast-adapted.gguf'),'--text',text,'--seed','43','--output',str(o)];t=time.time();p=subprocess.run(args,capture_output=True,text=True,encoding='utf8',errors='replace',timeout=1700,creationflags=subprocess.CREATE_NO_WINDOW);(r/'对比拟合-06-原字43-运行.log').write_text(p.stdout+'\n'+p.stderr,encoding='utf8');print('exit',p.returncode,'seconds',time.time()-t,flush=True)
if p.returncode:raise RuntimeError(p.stderr[-1000:])
(r/'原字43试听来源.json').write_text(json.dumps({'text':text,'intended':'香港万物荟保健食品工厂会逐项留好记录，说清成分风险。','seed':43,'prompt':'contrast-adapted.gguf','file':str(o),'sha256':hashlib.sha256(o.read_bytes()).hexdigest()},ensure_ascii=False,indent=2),encoding='utf8')

