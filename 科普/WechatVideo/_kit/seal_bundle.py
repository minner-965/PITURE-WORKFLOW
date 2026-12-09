"""Seal the seven verified volumes into a single ZIP64 Windows shipment."""
import argparse
import hashlib
import json
import os
import shutil
import zipfile
from pathlib import Path

KIT=Path(__file__).resolve().parent
ROOT=KIT.parent
GROUPS=('01-runtime','02-project','03-material','04-voice','05-apps','06-legacy','07-handoff')

def digest(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def command_bytes(path,bom=False):
    text=path.read_text('utf-8-sig').replace('\r\n','\n').replace('\n','\r\n')
    return text.encode('utf-8-sig' if bom else 'utf8')

def seal(stage,output,layout=False):
    output.mkdir(exist_ok=True,parents=True)
    parts=stage/'parts'
    descriptors=[json.loads((parts/(key+'.json')).read_text('utf8')) for key in GROUPS]
    key=hashlib.sha256(''.join(p['sha256'] for p in descriptors).encode()).hexdigest()
    data=dict(project='wanwuhui-wechat-series',schema=1,id=key,
              totalFiles=sum(p['count'] for p in descriptors),expandedBytes=sum(p['bytes'] for p in descriptors),
              largestVolume=max(p['zipBytes'] for p in descriptors),unpackSha256=digest(KIT/'unpack.py'),parts=descriptors)
    small={'bundle.json':json.dumps(data,ensure_ascii=False,indent=2).encode(),'Install.cmd':command_bytes(KIT/'Install.cmd'),
           'restore.ps1':command_bytes(KIT/'restore.ps1',bom=True),'unpack.py':(KIT/'unpack.py').read_bytes(),
           '新电脑使用手册.md':(ROOT/'新电脑使用手册.md').read_bytes()}
    if layout:
        payload=output/'payload';payload.mkdir(exist_ok=True)
        for item in descriptors:
            src=parts/item['file'];dest=payload/src.name
            if dest.is_file() and not os.path.samefile(src,dest):dest.unlink()
            if not dest.exists():os.link(src,dest)
        for name,content in small.items():(output/name).write_bytes(content)
        print('已展开外层安装目录',output,key,flush=True)
        return
    name='万物荟公众号视频工作台-20261127-Windows-x64.zip'
    zip_path=output/name;temp=output/(name+'.building')
    with zipfile.ZipFile(temp,'w',allowZip64=True,compression=zipfile.ZIP_STORED) as arch:
        for filename,content in small.items():arch.writestr(filename,content)
        for desc in descriptors:
            path=parts/desc['file']
            if path.stat().st_size!=desc['zipBytes']:raise ValueError('分包大小不一致 '+path.name)
            with path.open('rb') as src,arch.open('payload/'+path.name,'w',force_zip64=True) as dst:
                calc=hashlib.sha256()
                while block:=src.read(4*1024*1024):
                    calc.update(block);dst.write(block)
                if calc.hexdigest()!=desc['sha256']:raise ValueError('分包内容不一致 '+path.name)
            print('已封装',path.name,flush=True)
    temp.replace(zip_path)
    for name in ('Install.cmd','restore.ps1','新电脑使用手册.md','bundle.json'):
        (output/name).write_bytes(small[name])
    print(zip_path,zip_path.stat().st_size,flush=True)

def receipt(output,report):
    z=next(output.glob('*Windows-x64.zip'))
    data=json.loads(report.read_text('utf8'))
    if not all(k in data for k in ('editor','voice','remotion','hyperframes')):raise ValueError('复现报告未完成')
    wav=Path(data['voice']['wav'])
    sample='科普迁移配音验收.wav'
    data['voice']['wav']=sample
    result=json.dumps(data,ensure_ascii=False,indent=2).encode('utf8')
    with zipfile.ZipFile(z,'a') as archive:
        name='源机异目录复现报告.json'
        if name not in archive.namelist():
            archive.writestr(name,result,compress_type=zipfile.ZIP_DEFLATED)
            archive.write(wav,sample,compress_type=zipfile.ZIP_DEFLATED)
        elif archive.read(name)!=result:raise ValueError('本包已附有另一份验收记录')
    (output/'源机异目录复现报告.json').write_bytes(result)
    shutil.copy2(wav,output/sample)
    (output/'SHA256.txt').write_text(digest(z)+'  '+z.name+'\n','utf-8-sig')
    print((output/'SHA256.txt').read_text('utf-8-sig'),flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('stage',type=Path);parser.add_argument('output',type=Path);parser.add_argument('--receipt',type=Path)
    parser.add_argument('--layout',action='store_true',help='Create the expanded outer layout on the same drive as staged volumes')
    args=parser.parse_args()
    if args.receipt:receipt(args.output,args.receipt)
    else:seal(args.stage,args.output,args.layout)
