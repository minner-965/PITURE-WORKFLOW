"""Collect the pinned public registry sources and the style references used by this series."""
from collections import Counter
import hashlib
import json
from pathlib import Path,PurePosixPath
import shutil
import sys
import time
from urllib.request import Request,urlopen
import zipfile

HF='574b5e3d3bbf526809d268a6728f9c5ce52e18bb'
LEMO='8ca0dd805e214bcc1d30714cd5b9d21cc02a454b'

def get(url,dest):
    for attempt in range(3):
        try:
            with urlopen(Request(url,headers={'User-Agent':'Wanwu-workspace-transfer'}),timeout=100) as r,dest.open('wb') as out:
                shutil.copyfileobj(r,out,1024*1024)
            return
        except OSError:
            if attempt==2:raise
            time.sleep(2+attempt)

def main(stage):
    home=Path.home();out=stage/'handoff/style-library';out.mkdir(exist_ok=True,parents=True)
    gz=stage/'hf-registry-origin.zip'
    if not zipfile.is_zipfile(gz):get(f'https://codeload.github.com/heygen-com/hyperframes/zip/{HF}',gz)
    meta=stage/'hf-public-filelist.json'
    if not meta.is_file():
        tmp=stage/'hf-tree.json';get(f'https://api.github.com/repos/heygen-com/hyperframes/git/trees/{HF}?recursive=1',tmp)
        d=json.loads(tmp.read_text('utf8'))
        meta.write_text(json.dumps([r for r in d['tree'] if r['type']=='blob' and r['path'].startswith('registry/')]),'utf8')
    listed={e['path']:e['sha'] for e in json.loads(meta.read_text('utf8'))}
    recovered=set()
    with zipfile.ZipFile(gz) as z:
        for member in z.namelist():
            rel='/'.join(PurePosixPath(member).parts[1:])
            if member.endswith('/') or (rel not in listed and rel not in ('LICENSE','NOTICE')):continue
            data=z.read(member)
            check=hashlib.sha1(f'blob {len(data)}\0'.encode()+data).hexdigest()
            if rel in listed:
                if check!=listed[rel]:raise ValueError('Registry checksum mismatch '+rel)
                recovered.add(rel)
            target=out/'HyperFrames'/rel;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)
    if len(recovered)!=len(listed):raise ValueError('Registry source tree incomplete')
    local=home/'lemo-opuscar'
    target=out/'Lemo-Opuscar'
    shutil.copytree(local/'styles',target/'styles',dirs_exist_ok=True,ignore=shutil.ignore_patterns('.git'))
    for filename in ('AGENTS.md','DIRECTOR.md','TECHNIQUE.md','README.md','LICENSE'):
        shutil.copy2(local/filename,target/filename)
    # Read the separately exported core files at the exact commit recorded by the installed skill.
    extra=out/('lemo-opuscar-'+LEMO[:7]+'.zip')
    if not zipfile.is_zipfile(extra):raise ValueError('Lemo core archive is not ready')
    with zipfile.ZipFile(extra) as z:
        for member in z.infolist():
            if member.is_dir():continue
            rel=PurePosixPath(member.filename)
            if rel.is_absolute() or '..' in rel.parts:raise ValueError(member.filename)
            dest=target.joinpath(*rel.parts);dest.parent.mkdir(parents=True,exist_ok=True)
            with z.open(member) as fin,dest.open('wb') as fout:shutil.copyfileobj(fin,fout)
    for nm in ('fonts','opencv'):
        lib=home/'.cache/hyperframes'/nm
        if lib.is_dir():shutil.copytree(lib,out/'HyperFrames/cache'/nm,dirs_exist_ok=True)
    old=Path('E:/skill/万物荟科普视频制作-Skill.zip')
    if old.is_file():
        with zipfile.ZipFile(old) as z:
            if any(m.lower().endswith(('.wav','.mp3','.mp4')) for m in z.namelist()):raise ValueError('历史参考包包含已退役音轨')
        folder=stage/'handoff/context/历史技能交接';folder.mkdir(parents=True,exist_ok=True);shutil.copy2(old,folder/old.name)
    counts=Counter(p.parts[-3] for p in (out/'HyperFrames/registry').glob('*/*/registry-item.json'))
    d=dict(hyperframesCommit=HF,registryFiles=len(recovered),publicItems=dict(counts),lemoCommit=LEMO,
           lemoStyles=len(list((target/'styles').glob('*/STYLE.md'))))
    (out/'来源与版本.json').write_text(json.dumps(d,ensure_ascii=False,indent=2),'utf8')
    print(d,flush=True)

if __name__=='__main__':main(Path(sys.argv[1]))
