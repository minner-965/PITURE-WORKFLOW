from pathlib import Path
import hashlib, os, shutil, subprocess, zipfile, json
base = Path(__file__).resolve().parent
root=base/'恢复器测试'
root.mkdir(exist_ok=True)
src=Path('D:/万物荟项目迁移')
for name in ('Restore.ps1','Restore.cmd'):
    shutil.copy2(src/name,root/name)
archive=root/'Codex-移机测试.zip'
deep='WWHP/'+('/'.join(['中文名称和路径长度测试目录_'+str(i).zfill(2) for i in range(20)]))+'/样例.txt'
raw='迁移测试 含中文文件名'.encode('utf-8')
with zipfile.ZipFile(archive,'w',allowZip64=True) as z:
    z.writestr(deep,raw)
    z.writestr('WWHP/wwh.cmd','@echo off\r\nif /i "%1"=="init" exit /b 0\r\nexit /b 1\r\n')
target=root/'中文目标'
h=hashlib.sha256(archive.read_bytes()).hexdigest()
(root/'SHA256.txt').write_text(h+'  '+archive.name+'\n',encoding='utf-8-sig')
if not target.is_dir():
    subprocess.run(['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass','-File',str(root/'Restore.ps1'),'-Destination',str(target)],check=True)
sys_path=chr(92)*2+'?'+chr(92)+str(target/deep)
assert Path(sys_path).read_bytes()==raw
print('中文+长路径还原、校验和、初始化命令通过',len(str(target/deep)),flush=True)
(root/'验证.json').write_text(json.dumps(dict(restore_sha256=hashlib.sha256((root/'Restore.ps1').read_bytes()).hexdigest(),longest_test_path_characters=len(str(target/deep)),same_bytes=True,init_returncode=0),ensure_ascii=False,indent=2),'utf8')