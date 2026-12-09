from pathlib import Path
import hashlib, json, os
KIT = Path(__file__).resolve().parents[1]
RUN = Path(os.environ.get('WWHP_RUN', str(KIT/'run'))).resolve()
WORK = RUN/'factory/work/wanwuhui_1125'
SOURCE = KIT/'factory/work/wanwuhui_1125'
PY = KIT/'tools/python/python.exe'
FF = KIT/'tools/MixCut/bin/ffmpeg.exe'
FP = FF.with_name('ffprobe.exe')
def read_json(file):
    return json.loads(Path(file).read_text('utf-8-sig'))
def owned_media_root():
    rules = WORK/'制作规则.json'
    roots = read_json(rules).get('media_roots', []) if rules.is_file() else []
    return Path(roots[0]) if roots else KIT/'media'
def write_json(file,value):
    file=Path(file);file.parent.mkdir(parents=True,exist_ok=True)
    tmp=file.with_suffix(file.suffix+'.tmp')
    tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2),'utf8')
    os.replace(tmp,file)
def sha(file):
    with open(file,'rb') as stream: return hashlib.file_digest(stream,'sha256').hexdigest()
def environment():
    env=dict(os.environ)
    env.update(WWHP_ROOT=str(KIT),WWHP_RUN=str(RUN),PYTHONUTF8='1',PYTHONNOUSERSITE='1',PYTHONDONTWRITEBYTECODE='1',PYTHONIOENCODING='utf-8',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='4',OMP_NUM_THREADS='4',
               PYTHONPATH=os.pathsep.join(map(str,[KIT/'tools/pylib',KIT/'scripts'])),
               PATH=str(FF.parent)+os.pathsep+env['PATH'])
    env.pop('PYTHONHOME',None)
    return env

def native(path):
    absolute = str(Path(path).absolute())
    slash = chr(92)
    namespace = slash*2 + '?' + slash
    if os.name!='nt' or absolute.startswith(namespace):
        return Path(absolute)
    if absolute.startswith(slash*2):
        return Path(namespace+'UNC'+slash+absolute.lstrip(slash))
    return Path(namespace+absolute)
