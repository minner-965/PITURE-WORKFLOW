from pathlib import Path
import sys,shutil,json,hashlib
from contextlib import ExitStack
sys.path.insert(0,'F:/codex/矩阵制片/content')
from render import Speech
p=Path(__file__).parent;out=p/'第四段候选'/'seed79';out.mkdir(parents=True,exist_ok=True)
text='比如，规格书写的是果粉，包装上却写了提取物。万物荟给品牌做粉剂打样时，这两处就要对上。'
with ExitStack() as stack:
 s=Speech(stack); identity=s.voice_identity('真真'); f=s.record('真真',text,seed=79);shutil.copyfile(f,out/'line_4.wav')
(out/'source.json').write_text(json.dumps({'text':text,'seed':79,'identity':identity,'sha256':hashlib.sha256((out/'line_4.wav').read_bytes()).hexdigest()},ensure_ascii=False,indent=2),'utf8')
