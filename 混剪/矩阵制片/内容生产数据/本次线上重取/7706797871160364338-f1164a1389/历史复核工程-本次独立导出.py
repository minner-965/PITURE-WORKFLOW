import os,sys,json,glob,re,hashlib,subprocess,pathlib,tempfile,shutil,math
from pathlib import Path
base=Path('F:\\codex\\矩阵制片\\内容生产数据\\本次线上重取\\7706797871160364338-f1164a1389');other=base
out=Path('F:\\codex\\矩阵成片\\本次抖音实跑-20261130');out.mkdir(parents=True,exist_ok=True)
ff=Path(r'F:/codex/矩阵制片/程序/MixCut/bin/ffmpeg.exe');fp=ff.with_name('ffprobe.exe')
sys.path.insert(0,r'F:/codex/矩阵制片/content');from render import styled_text,timestamp
from matching import excluded_factory_media
root=Path(r'E:/共享文件夹/素材库');n=root/'网络素材（抖音）';own=root/'万物荟工厂/工厂竖屏素材/26.10.30';g=base/'graphics'
def f(folder,pattern):
 found=list(folder.glob(pattern));assert len(found)==1,(folder,pattern,len(found));return str(found[0])
def shot(id,num):
 dirs=list(n.rglob('*'+id));dirs=[d for d in dirs if d.is_dir()];assert len(dirs)==1,(id,dirs);return f(dirs[0],f'shot_{num:02d}_*.mp4')
def vid(p,reason,crop=None):return {'file':str(p),'type':'video','purpose':reason,'crop':crop}
def graphic(name,reason):return {'file':str(g/(name+'.png')),'type':'illustration','purpose':reason}
def v(id,num,reason,crop=None):return vid(shot(id,num),reason,crop)
def o(name,reason):return vid(own/name,reason)
box='7639344168048872713';walk='7101164383224499497';pack='7706797871160364338';pack2='7638988456202423571'
# Each outer list is one original paragraph; each inner list is a succession
# of visually verified scenes. Illustrations explicitly display 画面示意.
plans={
 1:[
 [graphic('box_open','盒盖半开和瓶子的概念示意')],
 [graphic('box_flip','翻盖遮挡的示意'),graphic('box_page','盒盖内页位置示意')],
 [graphic('box_page','瓶子与盒盖内页对照示意'),o('磨砂玻璃瓶成品3.mp4','自有成品瓶生产画面')],
 [v(box,4,'参考中电脑展示盒型开合'),v(box,8,'参考中的实体包装'),graphic('box_rotate','纸样开盒示意')],
 [o('磨砂玻璃瓶成品.mov','自有成品瓶生产画面'),graphic('box_open','包装与瓶子的配合示意'),o('瓶子在流水线上移动.mp4','自有瓶装生产')]],
 2:[
 [o('磨砂玻璃瓶成品3.mp4','自有成品瓶出线'),v(walk,16,'参考工厂换鞋柜')],
 [v(walk,21,'参考工厂换鞋'),v(walk,25,'参考工厂更换工作服'),v(walk,26,'参考工厂戴发帽及穿工作服')],
 [v(walk,27,'参考工厂洗手池'),v(walk,31,'参考工厂洗手动作'),v(walk,40,'参考工厂洁净区入口'),o('无菌消毒流程.mp4','自有工厂风淋室')],
 [o('清洁机器.mp4','自有工厂设备清洁'),graphic('certificates','证书脱敏样张局部')]],
 3:[
 [graphic('cups','两杯及品名遮盖的用法示意')],
 [graphic('cups','两杯对照示意'),graphic('tea','提起茶包的前后示意'),graphic('powder','粉末与勺子用法示意')],
 [graphic('ingredients','切碎植物与粉末的形态示意'),o('添加原材料.mp4','自有添加原材料画面'),o('混料.mp4','自有混料设备')],
 [o('添加原材料.mp4','自有工厂原料操作'),o('混料.mp4','自有工厂混料现场')]],
 4:[
 [graphic('order','运单号与静止纸箱的示意')],
 [graphic('order','买家与货物两端状态示意'),v('7709322862225607971',2,'第三方保健食品仓库实景'),graphic('label','面单打印与贴箱的步骤示意'),graphic('pickup','揽收状态示意')],
 [graphic('order','单号生成示意'),graphic('pickup','揽收状态示意'),v('7709322862225607971',4,'第三方仓库搬运实景，不作揽收记录'),graphic('timeline','单号与揽收时间节点示意')],
 [o('已完成灌装扣合瓶盖、流水线移动.mp4','自有瓶装生产'),o('磨砂玻璃瓶成品3.mp4','自有成品线'),graphic('pickup','货物交接示意')]],
 5:[
 [v(pack,3,'多列条包下行'),v(pack,4,'多列条包和蓝筐')],
 [v(pack,4,'横封与蓝筐'),v(pack,5,'手持条包封边', [44,84,432,768]),v(pack,4,'蓝筐收集条包')],
 [v(pack,5,'撕条包动作',[44,84,432,768]),v(pack,5,'参考设备条包手持动作',[44,84,432,768])],
 [o('混料.mp4','自有混料现场'),o('磨砂玻璃瓶成品3.mp4','自有成品线'),o('瓶子在流水线上移动.mp4','自有瓶装生产')]]}

def run(a,cwd=None):
 q=subprocess.run([str(x) for x in a],cwd=cwd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)
 if q.returncode:raise RuntimeError(q.stderr.decode('utf8','replace')[-1800:])
def probe(path):
 p=subprocess.run([str(fp),'-v','error','-show_entries','format=duration','-of','default=noprint_wrappers=1:nokey=1',str(path)],capture_output=True,check=True);return float(p.stdout)
def h(path):
 h=hashlib.sha256();
 with open(path,'rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
def esc(s):return str(s).replace('\\','＼').replace('{','｛').replace('}','｝').replace('\n',' ')
def create(number):
 sr=base/'speech.json';data=json.loads(sr.read_text('utf8'));entry=next(x for x in data if x['number']==number);paragraphs=entry['paragraphs'];assert len(paragraphs)==len(plans[number]),(number,len(paragraphs))
 original=Path(r'F:/codex/矩阵制片/内容生产数据/05-爆款素材原创裂变-五条新稿.md').read_text('utf8');chapter=re.split(r'(?m)^##\s+0[1-5]　',original)[number]; expected=[x.strip() for x in chapter.split('\n',1)[1].split('**配画面**')[0].strip().split('\n\n')][1:];assert [p['text'] for p in paragraphs]==expected
 title=entry['title'].replace(' / ','｜');print(f'开始合成 {number} {title}',flush=True);segments=[];subtitle_cues=[];cursor=0.;ass='''[Script Info]\nScriptType: v4.00+\nPlayResX: 720\nPlayResY: 1280\n[V4+ Styles]\nFormat: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding\nStyle: Title,Microsoft YaHei,40,&H00FFFFFF,&H000000FF,&H20101010,&H90000000,-1,0,0,0,100,100,0,0,1,3,1,8,38,38,145,1\nStyle: Voice,Microsoft YaHei,34,&H00FFFFFF,&H000000FF,&H20101010,&H90000000,-1,0,0,0,100,100,0,0,1,3,1,2,40,40,120,1\n[Events]\nFormat: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text\n'''
 with tempfile.TemporaryDirectory(dir=base) as tmp_s:
  tmp=Path(tmp_s);vfiles=[];afiles=[];idx=0
  for pi,(p,scenes) in enumerate(zip(paragraphs,plans[number])):
   dur=float(p['duration']);target=cursor+dur
   if number==5 and pi<3: ass+=f'Dialogue: 1,{timestamp(cursor)},{timestamp(target)},Title,,0,0,0,,{{\\an5\\pos(360,885)\\fs27}}包装设备参考画面\n'
   phrases=([['盯住靠左的那条。','它往下走的时候，旁边几列也一起动。'],['横着一合，一排小袋落进蓝筐。','再捡一条放大看，','刚才在机器上一闪而过的那道压纹，','就是手指捏着的封边。'],['粉剂想做独立条包，','拿在手里好不好撕，','包装打个实样就能试。'],['香港万物荟保健食品工厂','做香港全流程代工，','可以从这一条的长短和封口位置开始打样，','再定生产包装。']][pi] if number==5 else styled_text(esc(p['text']),19).split(r'\N')); assert ''.join(phrases)==esc(p['text']);total=sum(len(t) for t in phrases);used=0
   for phrase in phrases:
    start=cursor+dur*used/total;used+=len(phrase);end=target if used==total else cursor+dur*used/total
    ass+=f'Dialogue: 0,{timestamp(start)},{timestamp(end)},Voice,,0,0,0,,{{\\q2}}{phrase}\n';subtitle_cues.append({'text':phrase,'start':round(start,3),'end':round(end,3)})
   shutil.copyfile(p['audio'],tmp/f'a{pi}.wav');afiles.append(f"file 'a{pi}.wav'")
   for j,scene in enumerate(scenes):
    path=Path(scene['file']);assert path.is_file(),path
    if scene['type']=='video':assert not excluded_factory_media(path,h(path)),f'已排除素材：{path}'
    length=dur/len(scenes);fn=f'v{idx}.mp4';idx+=1
    if scene['type']=='video':
     actual=probe(path);args=['-stream_loop','-1','-i',path];vf=''
     if scene.get('crop'):
      x,y,w,hc=scene['crop'];vf=f'crop={w}:{hc}:{x}:{y},'
     vf+='scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,setsar=1,fps=30'
     if number==5 and pi<3 and path.name.startswith(('shot_03_','shot_04_')): vf+=',drawbox=x=130:y=844:w=470:h=86:color=black@1:t=fill'
    else:
     actual=None;args=['-loop','1','-framerate','30','-i',path];vf='scale=720:1280,setsar=1,fps=30'
    run([ff,'-v','error','-y',*args,'-an','-vf',vf,'-t',f'{length:.6f}','-c:v','libx264','-preset','ultrafast','-crf','22','-pix_fmt','yuv420p',tmp/fn]);vfiles.append(f"file '{fn}'")
    start=cursor+dur*j/len(scenes);end=cursor+dur*(j+1)/len(scenes)
    original_file=str(path); original_start=0.0
    metadata=path.parent/'来源.json'
    if metadata.exists():
     origin=json.loads(metadata.read_text('utf-8-sig'))
     found=next((x for x in origin.get('镜头',[]) if x.get('file')==path.name),None)
     if found:
      original_file=str(origin.get('原片') or path);original_start=float(found.get('start',0))
    segments.append({**scene,'sha256':h(path),'start':round(start,3),'end':round(end,3),'source':original_file,'sourceStart':original_start,'sourceEnd':round(original_start+min(length,actual),3) if actual else None,'looped':bool(actual and length>actual+.05),'exception':'同一对象连续动作' if number in (1,2,5) else None,'reason':'原文需要连续呈现开盒、入场或跟踪同一条包' if number in (1,2,5) else None})
   cursor=target
  (tmp/'v.txt').write_text('\n'.join(vfiles),'ascii');(tmp/'a.txt').write_text('\n'.join(afiles),'ascii');ass+=f'Dialogue: 1,0:00:00.00,{timestamp(cursor)},Title,,0,0,0,,{{\\q2}}{esc(title)}\n';(tmp/'captions.ass').write_text(ass,'utf-8-sig')
  version='candidate5' if number==5 else ('v3' if number==4 else 'v2');dest=out/f'{number:02d}-{entry["title"].split(" / ")[0]}-原文预览-{version}.mp4';assert not dest.exists(),dest
  run([ff,'-v','error','-y','-f','concat','-safe','1','-i','v.txt','-f','concat','-safe','1','-i','a.txt','-vf','ass=captions.ass','-map','0:v','-map','1:a','-t',f'{cursor:.6f}','-c:v','libx264','-preset','veryfast','-crf','21','-c:a','aac','-b:a','160k','-movflags','+faststart',dest],cwd=tmp)
  actual=probe(dest);assert abs(actual-cursor)<.25,(actual,cursor)
  evidence={'title':title,'file':str(dest),'sha256':h(dest),'seconds':actual,'paragraphs':paragraphs,'subtitle_cues':subtitle_cues,'subtitle_timing':'按段落实际配音时长及字数比例估算，未逐词强制对齐','shots':segments,'script_exact':True,'narration':'杨平 CosyVoice 本地逐段合成','gaps':{1:['盒盖遮挡品牌名的真实操作','自有成品瓶与纸样同时入镜'],2:['自有换鞋及更衣全程'],3:['两杯、提茶包、搅粉实拍及切碎植物与粉末同框'],4:['真实面单打印、贴箱及揽收'],5:['自有条包成品封边与打样']}.get(number,[])}
  (out/f'{number:02d}-逐镜与缺口-{version}.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf8');print('完成',dest,actual,flush=True)
if __name__=='__main__':
 for arg in sys.argv[1:]:create(int(arg))

