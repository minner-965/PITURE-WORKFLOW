import json,sys,subprocess,hashlib,time
from pathlib import Path
sys.path.insert(0,r'F:\codex\WechatVideo\work\account-series\2025-2026')
import factory_film
base=Path(r'F:\codex\WechatVideo\work\customs-work-20261130\QA\footage-test');lib=base/'library';lib.mkdir(parents=True,exist_ok=True);ff=Path(r'F:\codex\WechatVideo\_kit\voice\media_tools\ffbin-df95abcb0ce6\win32\ffmpeg.exe');factory_film.ff=ff;factory_film.library=lib
for name,filter in [('used.mp4','testsrc2=size=200x200:rate=30'),('alternate.mp4','smptebars=size=200x200:rate=30')]:
 subprocess.run([str(ff),'-v','error','-y','-f','lavfi','-i',filter,'-t','3','-c:v','libx264','-pix_fmt','yuv420p',str(lib/name)],check=True)
ep=base/'new';(ep/'film/assets').mkdir(parents=True,exist_ok=True);(base/'素材索引').mkdir(exist_ok=True)
(base/'素材索引/library.json').write_text(json.dumps({'old':{'path':'used.mp4'},'new':{'path':'alternate.mp4'}}),'utf8');(ep/'素材断点.json').write_text('{"shots":[]}','utf8');(ep/'plan.json').write_text('{}','utf8');(ep/'实拍选段.json').write_text(json.dumps({'scenes':[{'scene':0,'cuts':[{'key':'old','seconds':1,'alternatives':['new']}]}]}),'utf8')
with (lib/'used.mp4').open('rb') as f:sha=hashlib.file_digest(f,'sha256').hexdigest()
(base/'素材近期记录.json').write_text(json.dumps({'episodes':[{'episode':'other','status':'已核验','shots':[{'source':str(lib/'used.mp4'),'sha256':sha}]}]}),'utf8')
out=factory_film.clips(ep,{'scenes':[{'start':0,'duration':1}]});print('动态选片显式同用途候选:',out[0]['key']);assert out[0]['key']=='new'
