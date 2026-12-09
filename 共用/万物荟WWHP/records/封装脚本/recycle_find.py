from pathlib import Path
import sys,os,json
from gather import F,MAIN,BUILD
sid=sys.argv[1]
out=[]
for drive in ['C','D','E']:
    root=Path(drive+':/$Recycle.Bin')/sid
    if not root.is_dir():continue
    for index in root.glob('$I*'):
        if not index.is_file():continue
        try:
            v=index.read_bytes()
            version=int.from_bytes(v[:8],'little')
            original=v[28 if version==2 else 24:].decode('utf-16-le').rstrip(chr(0))
            ore=Path(original);pro=original.casefold()
            member=root/('$R'+index.name[2:])
            if not member.exists():continue
            factory=F.as_posix().lower() in ore.as_posix().lower()
            recent=MAIN.as_posix().lower() in ore.as_posix().lower()
            named=any(x in original for x in ['第一款粉包','香港仓发货','11月25日.mp3','万物荟跨境口播三条'])
            if not (factory or recent or named):continue
            out.append(dict(original=original,real=str(member),isdir=member.is_dir()))
        except (OSError,UnicodeError):continue
(BUILD/'recycle-targets.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),'utf8')
print('相关回收条目',len(out))
for r in out:
    if r['isdir'] or any(n in r['original'] for n in ['第一款粉包','香港仓发货','11月25日.mp3']):print(r['original'])