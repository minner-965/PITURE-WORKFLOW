from pathlib import Path
import sys,zipfile,subprocess,datetime
from gather import BUILD,KIT
sys.path.insert(0,str(KIT/'scripts'))
from where import read_json
dst=Path('D:/万物荟项目迁移')
tmp=next(dst.glob('*.building'))
with zipfile.ZipFile(tmp) as z:
    for k in ['voices/roles.json','project/work/reference-sources.json','tools/whisper-models/ggml-large-v3-turbo.bin','tools/q8/models/CosyVoice3-2512_Q8_0.gguf','optional/python310/python.exe']:
        assert z.getinfo('WWHP/'+k).file_size>0,k
q=read_json(KIT/'records/目录核对.json'); assert all(not r['missing'] and not r['different_size'] for r in q['directories'])
assert len(read_json(KIT/'records/迁移实测.json')['new_speech'])==2
assert len(read_json(KIT/'records/01-02复原实测.json'))==2
assert (KIT/'records/验收说明.md').is_file()
doc=KIT/'从这里开始.md';s=doc.read_text('utf-8-sig').replace('将整个交付文件夹复制到新电脑本地硬盘。同目录的完整 ZIP、SHA256.txt、Restore.cmd、Restore.ps1 一起带走。','在新电脑新建本地文件夹，将本次完整 ZIP、SHA256.txt、Restore.cmd、Restore.ps1 以及《先读我.md》复制到同一个目录。')
doc.write_text(s,'utf-8-sig')
import shutil
shutil.copy2(doc,dst/'先读我.md')
print('开始补入历史复原和交付记录、生成清单、从压缩包回读复核',datetime.datetime.now(),flush=True)
subprocess.run([sys.executable,'-B','-X','utf8','-u',BUILD/'archive.py','last'],check=True)
