import json,subprocess,hashlib,os
from pathlib import Path
base=Path(r'F:\codex\矩阵制片\内容生产数据\工厂音色训练\20261202-杨平新录\素材核查'); out=base/'原生音色备选';out.mkdir(exist_ok=False);(out/'frontends').mkdir(); q=Path(r'F:\codex\万物荟\WWHP\tools\q8');exe=q/'runtime/cosyvoice-cli.exe';f=q/'models/frontend-onnx';meta=[]
for group in ('拟合候选','扩展拟合候选','尾段拟合候选'):
 for line in (base/group/'manifest.jsonl').read_text('utf8').splitlines():
  v=json.loads(line);meta.append((group,v))
base_ref=base/'朗读参考/朗读参考-84.188-91.460.wav';base_text='你把完整的成分和要卖的地区告诉香港万物荟保健食品工厂，我们会把每项成分的风险跟你讲明白。'
def invoke(wav,text,dest):
 args=[str(exe),'--frontend-only','--speech-tokenizer',str(f/'speech_tokenizer_v3.int8.onnx'),'--campplus',str(f/'campplus.int8.onnx'),'--prompt-audio',str(wav),'--prompt-text',text,'--prompt-speech-output',str(dest),'--cpu']; r=subprocess.run(args,capture_output=True,text=True,encoding='utf8',errors='replace',timeout=180,creationflags=subprocess.CREATE_NO_WINDOW)
 if r.returncode:raise RuntimeError(str(r.stderr[-1000:]))
 return hashlib.sha256(dest.read_bytes()).hexdigest()
result=[]; h=invoke(base_ref,base_text,out/'base.gguf');print('base',h,flush=True)
for i,(group,row) in enumerate(meta):
 path=out/'frontends'/f'train-{i:02}.gguf';h=invoke(row['path'],row['text'],path);result.append({'group':group,'prompt':str(path),'sha256':h,'source_start':row['source_start'],'source_end':row['source_end'],'wav':row['path'],'text':row['text']});(out/'frontends.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8');print('done',i,flush=True)
