from pathlib import Path
import os,sys,json,hashlib
from gather import BUILD, KIT,MAIN,F,SHE
from zipfile import ZipFile
sys.path.insert(0,str(KIT/'scripts'))
from where import native,read_json,write_json
def files(folder):
    root=native(folder)
    def fail(error): raise error
    d={}
    for base,dirs,names in os.walk(root,onerror=fail):
        for name in names:
            p=Path(base)/name
            d[p.relative_to(root).as_posix()]=p.stat().st_size
    return d
pairs=[(MAIN,KIT/'project'),(F,KIT/'factory'),(Path('E:/素材共享'),KIT/'media'),(SHE/'outputs',KIT/'openings/outputs')]
a=[]
for src,dst in pairs:
    l,r=files(src),files(dst);missing=set(l)-set(r);extra=set(r)-set(l)
    sizes=[k for k in set(l)&set(r) if l[k]!=r[k]]
    a.append(dict(source=str(src),bundle=dst.relative_to(KIT).as_posix(),source_files=len(l),destination_files=len(r),source_bytes=sum(l.values()),missing=sorted(missing),different_size=sizes,extra=sorted(extra)))
    print(a[-1]['bundle'],len(l),len(r),'missing',len(missing),'different',len(sizes),'extra',len(extra),flush=True)
groups={}
for p in KIT.iterdir():
    if p.is_dir() and p.name not in ('run','records'):
        lst=files(p)
        groups[p.name]=dict(files=len(lst),bytes=sum(lst.values()),longest_relative_path=max([len(p.name)+1+len(k) for k in lst] or [0]))
d=dict(directories=a,inventory=groups,method='源目录与迁移目录逐相对路径核对文件存在及字节数；最终压缩包另对每文件验 SHA-256。')
write_json(KIT/'records/目录核对.json',d)
if any(r['missing'] or r['different_size'] for r in a): raise RuntimeError('见目录核对记录')
print('合计',sum(g['files'] for g in groups.values()),sum(g['bytes'] for g in groups.values()),flush=True)