import subprocess,json,hashlib,time
from pathlib import Path
root=Path(r'F:\codex\矩阵制片\内容生产数据\工厂音色训练\20261202-杨平新录\素材核查\原生音色备选');q=Path(r'F:\codex\万物荟\WWHP\tools\q8');exe=q/'runtime/cosyvoice-cli.exe';model=q/'models/CosyVoice3-2512_Q8_0.gguf';outputs=[]
for n,text in [(2,'先问工厂，配料表上哪些成分已经按销售地的要求核实过了？'),(6,'香港万物荟保健食品工厂会逐项留好记录，说清成分风险。')]:
 dst=root/f'对比拟合-{n:02}-seed42.wav';args=[str(exe),'--cpu','--threads','4','--model',str(model),'--prompt-speech',str(root/'contrast-adapted.gguf'),'--text',text,'--seed','42','--output',str(dst)];t=time.time();p=subprocess.run(args,capture_output=True,encoding='utf8',errors='replace',text=True,timeout=1700,creationflags=subprocess.CREATE_NO_WINDOW);(root/f'对比拟合-{n:02}-运行.log').write_text(p.stdout+'\n'+p.stderr,encoding='utf8');print('sentence',n,'rc',p.returncode,'seconds',round(time.time()-t,2),'out',str(dst),flush=True)
 if p.returncode or not dst.exists(): raise RuntimeError(p.stderr[-1200:])
 outputs.append({'sentence':n,'text':text,'file':str(dst),'sha256':hashlib.sha256(dst.read_bytes()).hexdigest(),'prompt':'contrast-adapted.gguf','seed':42});(root/'对比拟合试听来源.json').write_text(json.dumps(outputs,ensure_ascii=False,indent=2),encoding='utf8')

