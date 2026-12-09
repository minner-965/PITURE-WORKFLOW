from pathlib import Path
import contextlib, os,sys, hashlib, json,zipfile,datetime,time
from gather import BUILD,KIT
DEST=Path('D:/万物荟项目迁移')
DEST.mkdir(parents=True,exist_ok=True)
FINAL=DEST/'万物荟-Codex完整迁移-20261127.zip'
TMP=DEST/'万物荟-Codex完整迁移-20261127.building'
MAN=BUILD/'archive-entries.jsonl'
PREFIX='WWHP/'
text_ext={'.py','.txt','.json','.xml','.html','.md','.js','.css','.yaml','.yml','.ps1','.cmd','.log','.csv','.c','.h','.cpp','.hpp','.dll','.exe','.obj','.pyd','.lib','.pdb','.ttf','.ttc','.otf','.map','.pyc','.svg','.cs','.wav'}
def native(path):
    absolute = str(Path(path).absolute())
    slash = chr(92)
    namespace = slash*2 + '?' + slash
    if os.name!='nt' or absolute.startswith(namespace):
        return Path(absolute)
    if absolute.startswith(slash*2):
        return Path(namespace+'UNC'+slash+absolute.lstrip(slash))
    return Path(namespace+absolute)
def recursive(root):
    disk_root=native(root)
    def fail(error): raise error
    for here,dirs,names in os.walk(disk_root,onerror=fail):
        dirs.sort()
        relative=Path(here).relative_to(disk_root)
        for n in sorted(names):yield root/relative/n
def pack(z,file,out,metadata=True):
    name=file.relative_to(KIT).as_posix();file=native(file)
    info=zipfile.ZipInfo.from_file(file,PREFIX+name,strict_timestamps=False)
    info.compress_type=zipfile.ZIP_DEFLATED if file.suffix.lower() in text_ext and file.stat().st_size>=180 else zipfile.ZIP_STORED
    info._compresslevel=1
    h=hashlib.sha256();size=0
    with file.open('rb') as f,z.open(info,'w',force_zip64=True) as dest:
        while b:=f.read(1024*1024):
            dest.write(b);h.update(b);size+=len(b)
    if size!=info.file_size:raise OSError(name)
    if metadata:out.write(json.dumps(dict(path=name,bytes=size,sha256=h.hexdigest()),ensure_ascii=False,separators=(',',':'))+'\n')
def batch(label, paths, first=False):
    if first and (FINAL.exists() or TMP.exists()):raise FileExistsError(TMP)
    mode='w' if first else 'a'
    with zipfile.ZipFile(TMP,mode,allowZip64=True) as z,MAN.open(mode,encoding='utf8') as out:
        known=set(z.namelist())
        for path in paths:
            count=0
            for f in recursive(path) if path.is_dir() else [path]:
                if PREFIX+f.relative_to(KIT).as_posix() not in known:pack(z,f,out);count+=1
            out.flush();print(label,path.name,count,round(TMP.stat().st_size/1024**3,2),'GiB',flush=True)
if __name__=='__main__':
 phase=sys.argv[1]
 if phase=='first':
    batch('主档案',[KIT/n for n in ['project','media','factory','openings','history','inputs','voices']],True)
 elif phase=='tools':
    batch('运行环境和模型',[KIT/'tools',KIT/'optional'])
 elif phase=='last':
    disk_root=native(KIT);empty_dirs=[]
    def fail(e):raise e
    for where,subdirs,filenames in os.walk(disk_root,onerror=fail):
        where=Path(where)
        if where==disk_root and 'run' in subdirs:subdirs.remove('run')
        if not subdirs and not filenames:empty_dirs.append(where.relative_to(disk_root).as_posix())
    (KIT/'EMPTY-DIRECTORIES.json').write_text(json.dumps(sorted(empty_dirs),ensure_ascii=False,indent=2),'utf8')
    batch('交付文件', sorted(p for p in KIT.iterdir() if p.name not in ('MANIFEST.sha256.jsonl','run')))
    import shutil
    shutil.copyfile(MAN,KIT/'MANIFEST.sha256.jsonl')
    with zipfile.ZipFile(TMP,'a',allowZip64=True) as z:
        for directory in sorted(empty_dirs):
            info=zipfile.ZipInfo.from_file(native(KIT/directory),PREFIX+directory+'/',strict_timestamps=False)
            info.CRC=0
            z.mkdir(info)
        pack(z,KIT/'MANIFEST.sha256.jsonl',None,False)
    sha=hashlib.sha256()
    with TMP.open('rb') as f:sha=hashlib.file_digest(f,'sha256')
    expected={}
    for line in MAN.read_text('utf8').splitlines():
        x=json.loads(line);expected[PREFIX+x['path']]=x
    with zipfile.ZipFile(TMP) as z:
        names=z.namelist();assert len(set(names))==len(names)==len(expected)+len(empty_dirs)+1
        dirs={info.filename for info in z.infolist() if info.is_dir()}
        assert dirs=={PREFIX+d+'/' for d in empty_dirs}
        assert names[-1]==PREFIX+'MANIFEST.sha256.jsonl'
        manifest_hash=hashlib.sha256(z.read(names[-1])).hexdigest()
        assert manifest_hash==hashlib.sha256(MAN.read_bytes()).hexdigest()
        for i,info in enumerate(n for n in z.infolist()[:-1] if not n.is_dir()):
            row=expected[info.filename]
            if info.file_size!=row['bytes']:raise ValueError(info.filename)
            with z.open(info) as content:
                if hashlib.file_digest(content,'sha256').hexdigest()!=row['sha256']:raise ValueError(info.filename)
            if i and not i%25000:print('从包内复核',i,'/',len(expected),flush=True)
    st={'zip':FINAL.name,'size':TMP.stat().st_size,'files':len(expected),'empty_directories':len(empty_dirs),'payload_bytes':sum(v['bytes'] for v in expected.values()),'sha256':sha.hexdigest(),'manifest_sha256':manifest_hash,'verified':'每项从 ZIP 内读取并核对 SHA-256、大小和 ZIP CRC；另核对清单'}
    os.replace(TMP,FINAL)
    (DEST/'SHA256.txt').write_text(sha.hexdigest()+'  '+FINAL.name+'\n','utf-8-sig')
    (DEST/'校验结果.json').write_text(json.dumps(st,ensure_ascii=False,indent=2),'utf-8-sig')
    print(st,flush=True)
