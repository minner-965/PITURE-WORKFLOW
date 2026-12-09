from gather import *
import hashlib,json
rows=json.loads((KIT/'voices/roles.json').read_text('utf8'))['profiles']
for row in rows:
 ref=(KIT/'voices/db-ref'/row['ref_audio_path']).read_bytes()
 key=hashlib.sha256(ref+b'\x00'+row['ref_text'].encode('utf8')).hexdigest()
 p=ENGINE/'preview-data/engines/cosyvoice-gguf/prompts'/(key+'.gguf')
 if p.is_file():print(take((p,'voices/prompts/'+p.name)))
f=KIT/'scripts/studio.py';t=f.read_text('utf8')
t=t.replace("        with socket.socket() as sock:","        prompts=KIT/'voices/prompts'\n        if prompts.is_dir():shutil.copytree(prompts,data/'engines/cosyvoice-gguf/prompts',dirs_exist_ok=True)\n        with socket.socket() as sock:")
t=t.replace("env.update(PYTHONPATH=str(KIT/'tools/studio-packages'),","env.update(AUDIOSEAL_CACHE_DIR=str(KIT/'tools'),PYTHONPATH=str(KIT/'tools/studio-packages'),")
f.write_text(t,'utf8')
