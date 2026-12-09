from pathlib import Path
import sys,shutil,json,hashlib
from contextlib import ExitStack
sys.path.insert(0,'F:/codex/矩阵制片/content')
from render import Speech
out=Path(__file__).parent/'第二段候选'/'停顿-seed42';out.mkdir(exist_ok=True)
text='口岸关注的是配方里的，接骨木粉。《跨境白皮书》记下的这个案例，涉及一款婴幼儿复合维生素。'
with ExitStack() as stack:
 s=Speech(stack); identity=s.voice_identity('真真'); f=s.record('真真',text,seed=42);shutil.copyfile(f,out/'line_2.wav')
(out/'source.json').write_text(json.dumps({'text':text,'seed':42,'identity':identity,'sha256':hashlib.sha256((out/'line_2.wav').read_bytes()).hexdigest()},ensure_ascii=False,indent=2),'utf8')
