from pathlib import Path
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor
import json,os,sys,subprocess,hashlib,time
b=Path(__file__).resolve().parent
dist=Path('D:/万物荟项目迁移');target=Path('E:/WWHP-restore-1127');root=target/'WWHP'
status=json.loads((dist/'校验结果.json').read_text('utf-8-sig'))
archive=dist/status['zip']
assert archive.stat().st_size==status['size']
env=dict(os.environ);env.pop('WWHP_RUN',None);env.pop('WWHP_ROOT',None)
stamp=datetime.now().astimezone().isoformat(timespec='seconds')
def call(name,args,cwd):
    with (b/(name+'.log')).open('wb') as log:
        subprocess.run(args,cwd=cwd,env=env,check=True,stdout=log,stderr=subprocess.STDOUT)
    print(name,'通过',datetime.now(),flush=True)
if not root.is_dir():
    call('实际恢复',['powershell.exe','-NoLogo','-NoProfile','-ExecutionPolicy','Bypass','-File',str(dist/'Restore.ps1'),'-Destination',str(target)],dist)
if (target/'.wwh-restore').read_text('utf-8-sig').strip().lower()!=status['sha256']:raise RuntimeError('验证目录使用了其他压缩包')
def run(name,*words):
    call(name,['cmd.exe','/d','/c','wwh.cmd',*words],root)
with ThreadPoolExecutor(max_workers=2) as pool:
    verification=pool.submit(run,'新盘逐文件','verify')
    run('新盘重剪10','render','10');run('新盘比对10','compare','10')
    verification.result()
ref=next(r for r in json.loads((root/'records/reference.json').read_text('utf-8-sig')) if r['code']=='10')
new=root/'run'/ref['path']
with new.open('rb') as f:sha=hashlib.file_digest(f,'sha256').hexdigest()
assert sha==ref['sha256']
s=dict(started=stamp,completed=datetime.now().astimezone().isoformat(timespec='seconds'),tested_on='原 Windows x64 主机，使用交付的恢复器从 D 盘的最终 ZIP 完整解压到 E 盘新的空路径。',actual_directory=str(root),archive_sha256=status['sha256'],restored_content_files=status['files'],restored_empty_directories=status['empty_directories'],passes=['Restore.ps1 整包 SHA-256','Windows tar.exe 对完整 ZIP64 包实际解压','新目录自动初始化并核对依赖和角色','wwh.cmd verify 对新目录逐项核验 SHA-256 以及空目录','wwh.cmd render 10 在新盘再次导出','wwh.cmd compare 10 和原片逐字节相同'],newly_rendered_10={'bytes':new.stat().st_size,'sha256':sha,'seconds':ref['seconds'],'frames':ref['frames']},note='在另一台物理电脑上的运行由接收者在该机执行 init / doctor / render / compare 对照。')
(dist/'新盘实际恢复.json').write_text(json.dumps(s,ensure_ascii=False,indent=2),'utf-8-sig')
print('整包恢复完成',str(root),sha,flush=True)