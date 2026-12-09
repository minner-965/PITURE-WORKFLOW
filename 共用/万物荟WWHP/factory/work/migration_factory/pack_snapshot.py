"""Build the regular ZIP64 as two independently checkpointed capture passes."""
import argparse
import hashlib
import json
import os
import shutil
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
SCRATCH = Path('D:/万物荟迁移制作暂存-20261127')
OUTPUT = Path('D:/万物荟项目迁移/2026-11-27')
ARCHIVE = OUTPUT / 'WanWuHui-Factory-20261127.zip'
PART = ARCHIVE.with_suffix('.building')
LOG = SCRATCH/'captured.jsonl'
CHUNK = 2**20
STORED = {'.mp4','.mov','.mp3','.m4a','.jpg','.jpeg','.png','.zip','.7z','.gz','.cab','.whl',
          '.nupkg','.gguf','.safetensors','.onnx','.bin','.pt','.tar','.bz2','.xz','.webp','.pth'}


def ext(path):
    path = str(Path(path).absolute())
    if path.startswith('\\\\?\\'):
        return path
    return '\\\\?\\UNC\\'+path[2:] if path.startswith('\\\\') else '\\\\?\\'+path


def load_map(name):
    return json.loads((HERE/name/(name+'-map.json')).read_text('utf-8-sig'))


def bootstrap():
    """Small self-contained extraction interpreter assembled from the included CPython."""
    scratch = SCRATCH/'unpack-runtime.zip'
    python = Path(sys.executable).parent
    lib = SCRATCH/'python312.zip'
    with zipfile.ZipFile(lib,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=1) as z:
        for root, dirs, files in os.walk(python/'Lib'):
            dirs[:] = sorted(d for d in dirs if d not in ('site-packages','__pycache__','test','tests','idlelib','tkinter','turtledemo','ensurepip'))
            for name in sorted(files):
                if name.endswith('.py'):
                    path=Path(root)/name
                    z.write(path,path.relative_to(python/'Lib').as_posix())
    with zipfile.ZipFile(scratch,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=1) as z:
        z.write(lib,'python312.zip')
        for name in ('python.exe','python312.dll','python3.dll','vcruntime140.dll','vcruntime140_1.dll','LICENSE.txt'):
            z.write(python/name,name)
        for path in sorted((python/'DLLs').iterdir()):
            if path.is_file() and path.suffix.lower() in ('.pyd','.dll'):
                z.write(path,'DLLs/'+path.name)
        z.writestr('python312._pth','python312.zip\nDLLs\n.\n')
    return scratch


def walk(source, dest, exclude):
    path=Path(ext(source))
    if path.is_file():
        yield path,dest,False
        return
    if not path.is_dir():
        raise FileNotFoundError(source)
    def fail(error):
        raise error
    for base, dirs, files in os.walk(path, onerror=fail, followlinks=True):
        dirs.sort()
        rel=Path(base).relative_to(path).as_posix()
        prefix=dest if rel=='.' else dest+'/'+rel
        dirs[:]=[d for d in dirs if prefix+'/'+d not in exclude]
        yield Path(base),prefix,True
        for name in sorted(files):
            yield Path(base)/name,prefix+'/'+name,False


def add(z, log, seen, groups, exclude=()):
    for m in groups:
        print('Capturing',m['dest'],flush=True)
        for path,dest,isdir in walk(m['source'],m['dest'],exclude):
            key=dest.casefold()
            if key in seen:
                raise ValueError('Conflicting archive name: '+dest)
            seen.add(key)
            if isdir:
                z.mkdir(dest+'/')
                continue
            before=path.stat()
            info=zipfile.ZipInfo.from_file(path,dest,strict_timestamps=False)
            info.compress_type=zipfile.ZIP_STORED if path.suffix.lower() in STORED else zipfile.ZIP_DEFLATED
            info._compresslevel=1
            h=hashlib.sha256()
            with path.open('rb') as inp, z.open(info,'w',force_zip64=True) as out:
                while buf:=inp.read(CHUNK):
                    h.update(buf)
                    out.write(buf)
            after=path.stat()
            if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):
                raise RuntimeError('Changed during capture: '+str(path))
            log.write(json.dumps([dest,after.st_size,h.hexdigest(),str(path),after.st_mtime_ns],ensure_ascii=False)+'\n')
        log.flush()


def item(src,dst):
    return dict(source=str(src),dest=dst)


def first():
    OUTPUT.mkdir(parents=True,exist_ok=True); SCRATCH.mkdir(parents=True,exist_ok=True)
    if PART.exists() or ARCHIVE.exists():
        raise FileExistsError(PART)
    groups=[item(bootstrap(),'tools/unpack-runtime.zip'),item(HERE/'restore.py','tools/restore.py'),
            item(PROJECT,'project'),item('E:/素材共享','media/shared'),
            item(Path.home()/'Documents/Codex/2026-11-24/she/outputs','media/openings'),
            item(SCRATCH/'VC_redist.x64.exe','tools/VC_redist.x64.exe'),
            item(Path(shutil.which('codex.exe')).parent,'tools/codex-cli')]
    groups+=load_map('runtime')+load_map('voice')
    with zipfile.ZipFile(PART,'x',allowZip64=True) as z, LOG.open('w',encoding='utf8') as log:
        add(z,log,set(),groups,{'project/work/migration_factory'})
    (SCRATCH/'base.ready').write_text(str(PART.stat().st_size),'ascii')


def last():
    if not (SCRATCH/'base.ready').is_file() or ARCHIVE.exists():
        raise RuntimeError('Base pass must succeed first; published files are immutable')
    groups = [item(HERE,'project/work/migration_factory')] + load_map('context')
    legacy=HERE/'voice'/'legacy-voice-map.json'
    if legacy.exists():
        groups+=json.loads(legacy.read_text('utf-8-sig'))
    groups += [item(HERE/name,name) for name in ('README-新机使用.md','00-首次配置.cmd','setup.ps1')]
    groups += [item(HERE/'Extract.cmd','Extract.cmd')]
    old = [json.loads(line) for line in LOG.read_text('utf8').splitlines()]
    for dest,size,digest,source,mtime in old:
        st=os.stat(source)
        if (st.st_size, st.st_mtime_ns)!=(size,mtime):
            with open(source,'rb') as src:
                if hashlib.file_digest(src,'sha256').hexdigest()!=digest:
                    raise RuntimeError('Source changed after base capture: '+dest)
    with zipfile.ZipFile(PART,'a',allowZip64=True) as z, LOG.open('a',encoding='utf8') as log:
        seen={n.rstrip('/').casefold() for n in z.namelist()}
        add(z,log,seen,groups,{'project/work/migration_factory/__pycache__','project/work/migration_factory/voice/captured'})
        rows=[json.loads(line)[:3] for line in LOG.read_text('utf8').splitlines()]
        inventory=dict(format=1,algorithm='sha256',uncompressed_bytes=sum(r[1] for r in rows),
                       file_count=len(rows),files=rows)
        inventory_file=SCRATCH/'catalog.json'
        inventory_file.write_text(json.dumps(inventory,ensure_ascii=False,separators=(',',':')),'utf8')
        z.write(inventory_file,'catalog.json',compress_type=zipfile.ZIP_DEFLATED,compresslevel=3)
    os.replace(PART,ARCHIVE)
    shutil.copy2(HERE/'Extract.cmd',OUTPUT/'Extract.cmd')
    shutil.copy2(HERE/'README-新机使用.md',OUTPUT/'README-新机使用.md')
    print('ZIP',ARCHIVE,ARCHIVE.stat().st_size, 'FILES',len(rows), 'BYTES',inventory['uncompressed_bytes'])


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('phase', choices=('first','last'))
    first() if p.parse_args().phase=='first' else last()
