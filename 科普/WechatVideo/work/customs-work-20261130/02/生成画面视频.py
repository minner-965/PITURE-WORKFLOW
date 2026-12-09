import json,hashlib,subprocess
from pathlib import Path
p=Path(__file__).resolve().parent; base=Path(r'F:\codex\WechatVideo\_kit\materials\素材库'); ff=r'F:\codex\WechatVideo\_kit\voice\media_tools\ffbin-df95abcb0ce6\win32\ffmpeg.exe'
t=json.loads((p/'timing.json').read_text(encoding='utf8')); specs=[
 (0,56,'video','剂型（剪辑/三角形片剂.mp4','剂型动作示意，非涉事样品',True,'开场画面.png',420),
 (56,347,'still','frame2.png','海关原句与未公布原料名称',False,'',0),
 (347,551,'still','frame3.png','涉事批号与停用提示卡',False,'',0),
 (551,605,'video','万物荟工厂/工厂竖屏素材/26.10.30/分料.mov','原料分料，项目流程示意',False,'frame4.png',190),
 (605,680,'video','万物荟工厂/横屏剪辑素材/26.10.30/2026-05-28 141831.mp4','无标棕瓶灌装，灌装流程示意',False,'灌装背景.png',190),
 (680,794,'video','万物荟工厂/工厂竖屏素材/26.10.30/无菌消毒流程.mp4','进入洁净区，项目流程示意',False,'frame4.png',190),
 (794,1024,'video','合作画面（剪辑/1.mp4','文件沟通场景示意',True,'frame4.png',190)]
manifest=[];segments=[]
for i,(a,b,kind,rel,purpose,letter,back,y) in enumerate(specs):
 n=b-a;out=p/f'镜头-{i}.mp4'
 if kind=='still':
  src=p/rel;cmd=[ff,'-v','error','-y','-loop','1','-framerate','30','-i',str(src),'-frames:v',str(n),'-c:v','libx264','-preset','veryfast','-crf','18','-pix_fmt','yuv420p',str(out)]
 else:
  src=base/rel;crop='crop=iw:ih/2:0:ih/4,' if letter else ''; h=850 if i==0 else 930
  graph=f'[1:v]{crop}scale=1080:{h}:force_original_aspect_ratio=increase,crop=1080:{h},fps=30,setsar=1[v];[0:v][v]overlay=0:{y}:shortest=1,format=yuv420p[out]'
  cmd=[ff,'-v','error','-y','-loop','1','-framerate','30','-i',str(p/back),'-ss','0','-i',str(src),'-filter_complex',graph,'-map','[out]','-frames:v',str(n),'-c:v','libx264','-preset','veryfast','-crf','18',str(out)]
 subprocess.run(cmd,check=True);segments.append(out)
 manifest.append({'outputStart':round(a/30,3),'outputEnd':round(b/30,3),'role':purpose,'kind':kind,'source':str(src),'sha256':hashlib.sha256(src.read_bytes()).hexdigest(),'sourceStart':0 if kind=='video' else None,'sourceEnd':round(n/30,3) if kind=='video' else None})
lib=json.loads(Path(r'F:\codex\WechatVideo\work\account-series\2025-2026\素材索引\library.json').read_text(encoding='utf8')); lookup={v['path'].replace('/','\\'):k for k,v in lib.items()}
for shot in manifest:
 if shot['kind']=='video': shot['libraryId']=lookup.get(shot['source'].replace(str(base.parent)+'\\',''),'未收录')
 elif '原句' in shot['role']: shot['origin']='海关原文.html（海关总署进出口食品安全局原句截图）'
 else: shot['origin']='海关原文.html 的涉事批号及停用提示'
(p/'镜头清单.json').write_text(json.dumps({'说明':'开场剂型、工厂动作与沟通是项目示意，不表示被抽检样品或监管现场。证据镜保留原文摘句，批号及停用提示在画面直接展示。','镜头':manifest},ensure_ascii=False,indent=2),encoding='utf8')
lst=p/'片段列表.txt';lst.write_text(''.join("file '"+s.as_posix()+"'\n" for s in segments),encoding='utf8'); subprocess.run([ff,'-v','error','-y','-f','concat','-safe','0','-i',str(lst),'-c','copy','-movflags','+faststart',str(p/'picture.mp4')],check=True)
