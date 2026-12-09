import json,sys,subprocess,hashlib,math
from pathlib import Path
from PIL import Image,ImageDraw,ImageOps
sys.path.insert(0,'F:/codex/矩阵制片/content');from film_qc import _reviewed_physical_region
root=Path('F:/codex/矩阵制片/内容生产数据/成片质检待处理/0198de8a9175209edd1810f28e24f3fbb91185cb461fd833c984386c1ebfc64f');out=root/'源框独立复核-01-03-08';out.mkdir(exist_ok=True);report=json.loads((root/'质检报告.json').read_text('utf8'));checks=report['quality_check']['metrics']['source_overlay_checks'];ff='F:/codex/矩阵制片/程序/MixCut/bin/ffmpeg.exe'
for shot in (0,2,7):
 x=next(z for z in checks if z['shot_index']==shot);records=[];idx=0
 for j,(w,v) in enumerate(zip(x['winrt'],x['paddle'])):
  frame=out/f'shot-{shot+1:02}-frame-{j:02}.png';subprocess.run([ff,'-y','-nostdin','-v','error','-ss',str(x['sample_seconds'][j]),'-i',x['source'],'-frames:v','1',str(frame)],check=True,capture_output=True);image=Image.open(frame).convert('RGB');raw=[]
  for z in w['lines']:raw.append(('winrt',z['box'],z['text']))
  for box in v.get('detected_boxes',[]):raw.append(('paddle',box,''))
  seen=set()
  for detector,box,text in raw:
   box=tuple(round(k) for k in box)
   if box[2]<20 or box[3]<20 or box in seen:continue
   seen.add(box)
   if _reviewed_physical_region(x['source'],x['sha256'],x['sample_seconds'][j],box,w['width'],w['height']):continue
   idx+=1;xx,yy,ww,hh=box;margin=max(20,round(max(ww,hh)*.3));crop=image.crop((max(0,xx-margin),max(0,yy-margin),min(image.width,xx+ww+margin),min(image.height,yy+hh+margin)));crop.thumbnail((360,135));records.append({'index':idx,'time':x['sample_seconds'][j],'box':box,'detector':detector,'ocr':text,'frame':str(frame),'crop':crop})
 for offset in range(0,len(records),24):
  chunk=records[offset:offset+24];sheet=Image.new('RGB',(4*370,math.ceil(len(chunk)/4)*170),'white');dr=ImageDraw.Draw(sheet)
  for k,item in enumerate(chunk):
   left=(k%4)*370;top=(k//4)*170;dr.text((left+4,top+3),f"#{item['index']} t={item['time']:.3f} {item['detector']}",fill='black');sheet.paste(item['crop'],(left+4,top+28))
  file=out/f'shot-{shot+1:02}-sheet-{offset//24+1:02}.jpg';sheet.save(file,quality=92)
 for item in records:item.pop('crop')
 (out/f'shot-{shot+1:02}-boxes.json').write_text(json.dumps({'source':x['source'],'sha256':x['sha256'],'size':[x['winrt'][0]['width'],x['winrt'][0]['height']],'boxes':records},ensure_ascii=False,indent=2),encoding='utf8');print('shot',shot+1,'boxes',len(records),'sheets',math.ceil(len(records)/24),flush=True)
