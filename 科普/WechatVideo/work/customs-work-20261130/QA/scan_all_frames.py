import sys,json,subprocess,time,hashlib
from pathlib import Path
from PIL import Image
import zxingcpp
FF=r'F:\codex\WechatVideo\_kit\voice\media_tools\ffbin-df95abcb0ce6\win32\ffmpeg.exe'
FP=r'F:\codex\WechatVideo\_kit\voice\media_tools\ffbin-df95abcb0ce6\win32\ffprobe.exe'
path=Path(sys.argv[1]);out=Path(sys.argv[2]);base=out.parent
with path.open('rb') as f:before=hashlib.file_digest(f,'sha256').hexdigest()
info=json.loads(subprocess.check_output([FP,'-v','error','-select_streams','v:0','-show_entries','stream=width,height,avg_frame_rate,nb_frames:format=duration','-of','json',str(path)]));st=info['streams'][0];w,h=int(st['width']),int(st['height']);fps=st['avg_frame_rate'];nbytes=w*h
proc=subprocess.Popen([FF,'-v','error','-i',str(path),'-map','0:v:0','-vsync','0','-pix_fmt','gray','-f','rawvideo','-'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,bufsize=1024*1024)
count=0;hits=[];started=time.time()
while True:
 raw=bytearray()
 while len(raw)<nbytes:
  b=proc.stdout.read(nbytes-len(raw))
  if not b:break
  raw.extend(b)
 if not raw:break
 if len(raw)!=nbytes:raise RuntimeError('不完整帧')
 img=Image.frombytes('L',(w,h),bytes(raw)); result=zxingcpp.read_barcodes(img,formats=zxingcpp.BarcodeFormat.QRCode,try_rotate=True,try_downscale=True)
 if result:
  hits.append({'frame':count,'values':[x.text for x in result]})
  if len(hits)<=2:img.save(base/(out.stem+'-hit-'+str(count)+'.png'))
 count+=1
 if count%300==0:print('frames',count,flush=True)
rc=proc.wait();err=proc.stderr.read().decode('utf8','replace')
if rc:raise RuntimeError(err)
with path.open('rb') as f:after=hashlib.file_digest(f,'sha256').hexdigest()
if after!=before:raise RuntimeError('扫描时文件发生变化，结果无效')
result={'file':str(path),'sha256':before,'dimensions':[w,h],'fps':fps,'duration':float(info['format']['duration']),'declared_frames':st.get('nb_frames'),'decoded_frames':count,'qr_hits':hits,'seconds':round(time.time()-started,2)}
out.write_text(json.dumps(result,ensure_ascii=False,indent=2),'utf8');print(json.dumps(result,ensure_ascii=False),flush=True)
