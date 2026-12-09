import json,sys,random,shutil
from pathlib import Path
from PIL import Image,ImageOps
sys.path.insert(0,r'F:\codex\WechatVideo\_kit')
from material_audit import inspect,commit
base=Path(r'F:\codex\WechatVideo\work\customs-work-20261130\QA\diversity-test');base.mkdir(parents=True,exist_ok=True)
random.seed(2); im=Image.new('RGB',(96,96)); pix=im.load()
for y in range(96):
 for x in range(96):pix[x,y]=((x*5+y*3)%256,(x*x+y*7)%256,(x*3+y*y)%256)
im.save(base/'a.png');ImageOps.mirror(im).save(base/'mirror.png');im.crop((9,9,86,86)).save(base/'crop.png')
random.seed(9); im2=Image.new('RGB',(96,96));im2.putdata([(random.randrange(256),random.randrange(256),random.randrange(256)) for _ in range(96*96)]);im2.save(base/'new.png');shutil.copy(base/'a.png',base/'copy.png')
def shot(p,n):return {'source':str(base/p),'sourceStart':0,'sourceEnd':1,'start':n*2,'end':n*2+1,'purpose':'说明工序'}
def make(name,shots):
 d=base/name;d.mkdir(exist_ok=True);(d/'素材使用清单.json').write_text(json.dumps({'shots':shots},ensure_ascii=False),'utf8');return d
history=base/'history.json';history.unlink(missing_ok=True)
try:inspect(make('duplicate',[shot('a.png',0),shot('copy.png',1)]),history);raise Exception('同源未拦')
except ValueError as e:print('同源复制拦截:',e)
first=inspect(make('first',[shot('a.png',0)]),history);commit(first,history)
try:inspect(make('mirror',[shot('mirror.png',0)]),history);raise Exception('镜像未拦')
except ValueError as e:print('跨片镜像拦截:',e)
try:inspect(make('crop',[shot('crop.png',0)]),history);raise Exception('裁切未拦')
except ValueError as e:print('跨片裁切拦截:',e)
inspect(make('fresh',[shot('new.png',0)]),history);print('不同素材通过')
