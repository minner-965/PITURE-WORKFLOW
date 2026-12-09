from pathlib import Path
import os,sys,shutil
from datetime import datetime
from gather import BUILD,KIT,F
sys.path.insert(0,str(KIT/'scripts'))
from where import read_json,write_json,sha,native
record=KIT/'records/目录核对.json';q=read_json(record);row=next(r for r in q['directories'] if r['bundle']=='factory')
src=native(F);dest=native(KIT/'factory')
def files(root):
    pending=[(root,'')];result={}
    while pending:
        folder,prefix=pending.pop()
        with os.scandir(folder) as entries:
            for e in entries:
                key=prefix+e.name
                if e.is_dir():pending.append((e.path,key+'/'))
                else:result[key]=e.stat().st_size
    return result
s,d=files(src),files(dest)
missing=set(s)-set(d)
changed={k for k in s.keys()&d.keys() if s[k]!=d[k]}
for key in sorted(missing|changed):
    if key not in row['missing'] and key not in row['different_size'] and not key.startswith('work/migration_factory/'):raise ValueError('新增改动待复核 '+key)
    a,b=src/key,dest/key
    b.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(a,b)
    assert sha(a)==sha(b)
scope=[]
for k in row['missing']:
    a,b=src/k,dest/k
    if not a.is_file() or not b.is_file() or sha(a)!=sha(b):raise ValueError(k)
    scope.append(k)
d=files(dest)
assert s==d,{'still_missing':list(set(s)-set(d))[:6],'extra':list(set(d)-set(s))[:6],'changed':[k for k in s.keys()&d.keys() if s[k]!=d[k]][:6]}
row.update(source_files=len(s),destination_files=len(d),source_bytes=sum(s.values()),missing=[],different_size=[],extra=[],added_during_snapshot=dict(files_verified=len(scope),scope='补入截止核对时的工厂交接子目录。另将原工程中指向 FFmpeg 的 Windows 符号链接保存为对应二进制文件。',sha256_verified=True),captured_at=datetime.now().astimezone().isoformat(timespec='seconds'))
for k in ('history','factory','scripts'):
    v=files(native(KIT/k));q['inventory'][k]={'files':len(v),'bytes':sum(v.values()),'longest_relative_path':max(len(k)+1+len(x) for x in v)}
write_json(record,q)
print('工厂源目录的路径和大小逐一相同',len(s),'文件',sum(s.values()),'字节，已补入',len(scope),'项',flush=True)