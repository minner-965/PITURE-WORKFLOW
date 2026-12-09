"""Restore the exact verified contents of a shipment into a newly created workspace."""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path, PurePosixPath

CHUNK=1024*1024

def sha(path):
    with path.open('rb') as fp:return hashlib.file_digest(fp,'sha256').hexdigest()

def safe_target(root, name):
    p=PurePosixPath(name)
    if not p.parts or p.is_absolute() or '..' in p.parts or '\\' in name or ':' in name:
        raise ValueError('无效分包路径 '+name)
    return root.joinpath(*p.parts)

def extract(volume, desc, dest, resume):
    key=Path(desc['file']).stem
    manifest='_kit/manifests/'+key+'.jsonl'
    with zipfile.ZipFile(volume) as arch:
        text=arch.read(manifest)
        if hashlib.sha256(text).hexdigest()!=desc['manifestSha256']:raise ValueError('清单损坏 '+key)
        rows=[json.loads(s) for s in text.splitlines()]
        if (len(rows)!=desc['count'] or sum(r[1] for r in rows)!=desc['bytes'] or
            len(arch.infolist())!=len(rows)+1 or len({r[0].casefold() for r in rows})!=len(rows)):
            raise ValueError('分包目录、文件数量或容量异常 '+key)
        for name,size,digest,modified in rows:
            out=safe_target(dest,name)
            out.parent.mkdir(parents=True,exist_ok=True)
            if resume and out.is_file() and out.stat().st_size==size and sha(out)==digest:
                continue
            tmp=out.with_name(out.name+'.whrestore.tmp')
            result=hashlib.sha256()
            info=arch.getinfo(name)
            if info.file_size!=size:raise ValueError('压缩包大小不符 '+name)
            with arch.open(info) as src,tmp.open('wb') as wr:
                while chunk:=src.read(CHUNK):
                    result.update(chunk);wr.write(chunk)
            if result.hexdigest()!=digest:
                raise ValueError('文件内容校验失败 '+name)
            os.utime(tmp,ns=(modified,modified))
            tmp.replace(out)
        f=safe_target(dest,manifest);f.parent.mkdir(exist_ok=True,parents=True);f.write_bytes(text)

def stage_part(outer, name, cache, expected):
    target=cache/name
    if target.is_file() and sha(target)==expected: return target
    digest=hashlib.sha256()
    tmp=target.with_suffix('.part')
    with outer.open('payload/'+name) as inp,tmp.open('wb') as out:
        while data:=inp.read(CHUNK):
            out.write(data);digest.update(data)
    if digest.hexdigest()!=expected:raise ValueError('传输损坏，请重新复制 '+name)
    tmp.replace(target);return target

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('source',type=Path);parser.add_argument('destination',type=Path)
    a=parser.parse_args();plain=a.destination.resolve()
    dest=Path('\\\\?\\'+str(plain)) if os.name=='nt' and not str(plain).startswith('\\\\') else plain
    cache=dest/'_restore_cache'
    bundle=a.source.resolve()
    outer=zipfile.ZipFile(bundle) if bundle.is_file() else None
    try:
        specs=json.loads(outer.read('bundle.json') if outer else (bundle/'bundle.json').read_bytes())
        progress=cache/'progress.json'
        if progress.exists():
            state=json.loads(progress.read_text('utf8'))
            if state['id']!=specs['id']:raise ValueError('目标目录正恢复另一份快照')
        else: state={'id':specs['id'],'done':[],'started':[]}
        def save():
            t=progress.with_suffix('.tmp');t.write_text(json.dumps(state),'utf8');t.replace(progress)
        save()
        for part in specs['parts']:
            name=part['file']
            if name in state['done']:continue
            print('正在恢复并校验',name,part['count'],'个文件',flush=True)
            if outer: volume=stage_part(outer,name,cache,part['sha256'])
            else:
                volume=bundle/'payload'/name
                if sha(volume)!=part['sha256']:raise ValueError('分包摘要不符 '+name)
            partial=name in state['started']
            if not partial:state['started'].append(name);save()
            extract(volume,part,dest,partial)
            state['done'].append(name);save()
            if outer and volume.parent==cache:volume.unlink()
        (dest/'_kit/bundle.json').write_text(json.dumps(specs,ensure_ascii=False,indent=2),'utf8')
    finally:
        if outer:outer.close()
    installed=plain/'_kit/runtime/python/python.exe'
    subprocess.run([str(installed),'-B',str(plain/'_kit/setup_workspace.py')],cwd=plain,check=True)
    (dest/'_kit/restore.complete.json').write_text(json.dumps({'id':specs['id'],'files':sum(p['count'] for p in specs['parts']),
        'destination':str(plain)},ensure_ascii=False,indent=2),'utf8')
    print('恢复和核验完成',plain,flush=True)

if __name__=='__main__':main()
