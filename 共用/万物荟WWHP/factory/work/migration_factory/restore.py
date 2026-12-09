"""Extract the snapshot into an empty root, validating every member while writing."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import sys
import time
import zipfile


def long_path(path):
    name = os.path.abspath(path)
    if name.startswith('\\\\?\\'):
        return Path(name)
    return Path('\\\\?\\UNC\\' + name[2:] if name.startswith('\\\\') else '\\\\?\\' + name)


def safe_name(name):
    n=PurePosixPath(name.rstrip('/'))
    if n.is_absolute() or not n.parts or str(n)!=name.rstrip('/') or any(
            part in ('.','..') or ':' in part or '\\' in part for part in n.parts):
        raise ValueError('Unexpected archive path: '+name)
    return n


def sha(path):
    with path.open('rb') as src:
        return hashlib.file_digest(src,'sha256').hexdigest()


def sanitize_voice_seed(path):
    """Drop retired factory Yangping profiles from a newly extracted seed only."""
    import importlib.util, sqlite3
    from contextlib import closing
    checker=Path('F:/codex/矩阵制片/content/check_sync.py')
    if not checker.is_file():
        raise ValueError('需要当前工厂音色规则以安全迁移角色种子。')
    spec=importlib.util.spec_from_file_location('_factory_sync_audit',checker)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    with closing(sqlite3.connect(path)) as conn:
        ids=[str(row[0]) for row in conn.execute('SELECT id FROM voice_profiles')]
        retired=[role for role in ids if any(role.lower().startswith(old) for old in module.OLD_IDS)]
        with conn:
            conn.executemany('DELETE FROM voice_profiles WHERE id=?',[(role,) for role in retired])
    return len(retired)


def restore(archive, destination, verify_only=False):
    root=long_path(destination)
    root.mkdir(exist_ok=True, parents=True)
    with zipfile.ZipFile(archive) as zipf:
        cbytes=zipf.read('catalog.json')
        catalog=json.loads(cbytes)
        identity=hashlib.sha256(cbytes).hexdigest()
        marker=root/'.factory-restore.json'
        initialized=root/'.factory-configured'
        if initialized.exists() and not verify_only:
            raise ValueError('目标已经配置，重新展开请另选空目录，以保存已有工作。')
        resume=marker.is_file()
        saved=json.loads(marker.read_text('utf8')) if resume else {}
        sanitized=saved.get('sanitized_seeds',{})
        if resume:
            if json.loads(marker.read_text('utf8')).get('catalog')!=identity:
                raise ValueError('目标目录中的文件属于另一份迁移包。')
        elif any(root.iterdir()) and not verify_only:
            raise ValueError('请选择空目录，或选择同一迁移包上次解包中断的目录。')
        rows={n:(s,h) for n,s,h in catalog['files']}
        infos=zipf.infolist()
        files={i.filename for i in infos if not i.is_dir()}
        if (set(rows)|{'catalog.json'}!=files or len(rows)!=catalog['file_count']
                or len({i.filename.rstrip('/').casefold() for i in infos})!=len(infos)):
            raise ValueError('Archive entries do not match the catalog')
        if not verify_only:
            if not resume and shutil.disk_usage(root).free < catalog['uncompressed_bytes']+512*2**20:
                raise OSError('目标盘可用空间不足。')
            marker.write_text(json.dumps({'catalog':identity,'complete':False}),encoding='utf8')
        n=0; total=0; folders=Counter(); last=time.monotonic()
        for info in infos:
            rel=safe_name(info.filename)
            out=root.joinpath(*rel.parts)
            if info.is_dir():
                if not verify_only:
                    out.mkdir(parents=True,exist_ok=True)
                continue
            if info.filename=='catalog.json':
                if not verify_only:
                    out.write_bytes(cbytes)
                continue
            size,digest=rows[info.filename]
            if info.file_size!=size:
                raise ValueError('Wrong member size: '+info.filename)
            if out.is_file() and (resume or verify_only) and ((out.stat().st_size==size and sha(out)==digest) or (info.filename in sanitized and sha(out)==sanitized[info.filename])):
                pass
            elif verify_only:
                raise ValueError('File missing or no longer matches the snapshot: '+info.filename)
            else:
                out.parent.mkdir(parents=True,exist_ok=True)
                temp=out.with_name(out.name+'.factory-extracting')
                h=hashlib.sha256()
                with zipf.open(info,'r') as src,temp.open('wb') as dst:
                    while buf:=src.read(2**20):
                        h.update(buf)
                        dst.write(buf)
                if h.hexdigest()!=digest:
                    raise ValueError('SHA-256 mismatch: '+info.filename)
                if info.filename in ('voice-assets/seed/desktop.db','voice-assets/seed/q8.db'):
                    if sanitize_voice_seed(temp): sanitized[info.filename]=sha(temp)
                os.replace(temp,out)
                if info.filename in sanitized: marker.write_text(json.dumps({'catalog':identity,'complete':False,'sanitized_seeds':sanitized}),encoding='utf8')
            n+=1;total+=size;folders[rel.parts[0]]+=1
            if time.monotonic()-last>25:
                print(f'{n}/{len(rows)} files, {total/2**30:.1f} GiB',flush=True)
                last=time.monotonic()
        if not verify_only:
            marker.write_text(json.dumps(dict(catalog=identity,complete=True,files=n,bytes=total,
                                             groups=folders,sanitized_seeds=sanitized),indent=2),encoding='utf8')
        print(f'PASS  {n} files  {total:,} bytes  SHA-256; {destination}',flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('archive');p.add_argument('destination')
    p.add_argument('--verify-only', action='store_true')
    a=p.parse_args()
    restore(a.archive,a.destination,a.verify_only)
