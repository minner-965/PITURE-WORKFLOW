import json,hashlib,subprocess,shutil,sys
from pathlib import Path
p=Path(r'F:\codex\WechatVideo\work\customs-work-20261130\01');root=Path(r'F:\codex\WechatVideo\_kit\materials');ff=Path(r'F:\codex\WechatVideo\work\hyperframes-tools\ffmpeg\bin\ffmpeg.exe')
shots=[('素材库/海运港口（剪辑/9.mp4',0,2.4,4.2,'跨境渠道示意'),('素材库/万物荟工厂/工厂竖屏素材/26.10.30/瓶子正位.mp4',0,3.333333,31.166667,'理瓶流程示意'),('素材库/万物荟工厂/工厂竖屏素材/26.10.30/操作机器2.mp4',0,3.0,25.933333,'生产流程示意'),('素材库/万物荟工厂/工厂竖屏素材/26.10.30/瓶盖+瓶子流水线.mov',0,2.233333,28.933333,'包装流程示意')]
base=p/'picture-base.mp4'
if not base.exists():shutil.copy2(p/'picture.mp4',base)
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
manifest=[]
for path,s,e,at,purpose in shots:
 f=root/path;assert f.is_file();manifest.append(dict(source=path,sha256=sha(f),sourceStart=s,sourceEnd=e,filmStart=at,filmEnd=round(at+e-s,3),purpose=purpose))
manifest.extend([dict(source='media/can-bottom.mp4',filmStart=11.9,filmEnd=19.5,purpose='唯一罐底动画，两字段逐项高亮'),dict(source='media/onscreen-card.png',filmStart=19.5,filmEnd=22.733333,purpose='端内处置核对信息卡'),dict(source='素材库/三个证书/产品检查证书.png',filmStart=34.5,filmEnd=38.733333,purpose='证书标题裁切，仅作自有项目示例')])
(p/'shots.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),'utf8')
cmd=[str(ff),'-v','error','-y','-i',str(base)]
for path,s,e,at,purpose in shots:cmd+=['-ss',str(s),'-t',str(e-s),'-i',str(root/path)]
for name in ['start','port','factory','packing','cert']:cmd+=['-loop','1','-i',str(p/'media'/f'overlay-{name}.png')]
cmd+=['-loop','1','-i',str(p/'media/certificate.png'),'-loop','1','-i',str(p/'media/opening-check.png'),'-loop','1','-i',str(p/'media/onscreen-card.png')]
graph=[]
for i,(_,s,e,at,_) in enumerate(shots,1):graph.append(f'[{i}:v]'+('crop=iw*0.65:ih:0:0,' if i==3 else '')+f'fps=30,scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2:color=0x10292b,'+('delogo=x=500:y=780:w=210:h=110,' if i==3 else '')+f'setsar=1,setpts=PTS-STARTPTS+{at}/TB[v{i}]')
graph+=['[11:v]scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2:color=0x10292b,setsar=1[startpic]', '[10:v]scale=1080:1920,setsar=1[certpic]', '[12:v]scale=1080:1920,setsar=1[cardpic]']
last='0:v'
for idx,(stream,a,b) in enumerate([('startpic',0,4.2),('v1',4.2,6.6),('v2',31.166667,34.5),('v3',25.933333,28.933333),('v4',28.933333,31.166667),('certpic',34.5,38.733333),('cardpic',19.5,25.933333)]):
 out=f'b{idx}';graph.append(f'[{last}][{stream}]overlay=0:0:enable=\'between(t,{a},{b})\':eof_action=pass[{out}]');last=out
for j,(inputidx,a,b) in enumerate([(5,0,0),(6,4.2,6.6),(8,31.166667,34.5),(7,25.933333,28.933333),(8,28.933333,31.166667),(9,34.5,38.733333)]):
 out=f'l{j}';graph.append(f'[{last}][{inputidx}:v]overlay=0:0:enable=\'between(t,{a},{b})\':eof_action=pass[{out}]');last=out
graph.append(f'[{last}]split=2[t1][t2]');graph.append('[t1]trim=start_frame=0:end_frame=672,setpts=PTS-STARTPTS[x1]');graph.append('[t2]trim=start_frame=773:end_frame=1162,setpts=PTS-STARTPTS[x2]');graph.append('[x1][x2]concat=n=2:v=1:a=0[out]')
cmd+=['-filter_complex',';'.join(graph),'-map','[out]','-an','-r','30','-frames:v','1061','-c:v','libx264','-preset','veryfast','-crf','18','-pix_fmt','yuv420p',str(p/'picture-recut.mp4')]
subprocess.run(cmd,check=True);shutil.copy2(p/'picture-recut.mp4',p/'picture.mp4')
subprocess.run([sys.executable,str(p/'make_manifest.py')],check=True)
sys.path.insert(0,r'F:\codex\WechatVideo\_kit');from setup_workspace import env
e=env();py=r'F:\codex\WechatVideo\_kit\runtime\python\python.exe';subprocess.run([py,r'F:\codex\.agents\skills\wanwuhui-science-video\scripts\finish.py',str(p)],env=e,check=True);subprocess.run([py,r'F:\codex\矩阵制片\delivery.py','single',str(p)],env=e,check=True)

