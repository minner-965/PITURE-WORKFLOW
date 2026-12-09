import subprocess,json,hashlib,sys,time
from pathlib import Path
model_name=sys.argv[1];prompt=Path(sys.argv[2]);root=Path(r'F:\codex\矩阵制片\内容生产数据\工厂音色训练\20261202-杨平新录\素材核查\原生音色备选')/model_name;root.mkdir(exist_ok=True);q=Path(r'F:\codex\万物荟\WWHP\tools\q8');model=q/'models/CosyVoice3-2512_Q8_0.gguf';exe=q/'runtime/cosyvoice-cli.exe';sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();p_hash=sha(prompt); rows=[]
for n,seed,text in [(2,42,'先问工厂，配料表上哪些成分已经按销售地的要求核实过了？'),(6,43,'香港万物荟保健食品工厂会逐项留好记录，说清成分风险。')]:
 output=root/f'{n:02}-seed{seed}.wav';args=[str(exe),'--cpu','--threads','4','--model',str(model),'--prompt-speech',str(prompt),'--text',text,'--seed',str(seed),'--output',str(output)];t=time.time();p=subprocess.run(args,capture_output=True,text=True,encoding='utf8',errors='replace',timeout=1700,creationflags=subprocess.CREATE_NO_WINDOW);(root/f'{n:02}-log.txt').write_text(p.stdout+'\n'+p.stderr,encoding='utf8');print(model_name,n,'code',p.returncode,'seconds',round(time.time()-t,1),flush=True)
 if p.returncode or not output.exists():raise RuntimeError(p.stderr[-1000:])
 if sha(prompt)!=p_hash:raise RuntimeError('prompt changed during run')
 rows.append({'sentence':n,'seed':seed,'text':text,'audio':str(output),'sha256':sha(output),'prompt_path':str(prompt),'prompt_sha256':p_hash,'model_sha256':sha(model),'engine':'cosyvoice-cli CPU','sample_rate':'24000 mono'});(root/'samples.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf8')
