import json,hashlib
from pathlib import Path
p=Path(__file__).resolve().parent;root=Path(r'F:\codex\WechatVideo\_kit\materials');sc=[]
def add(src,a,b,c,d,role,shared=False):
 f=(root if shared else p)/src;sc.append(dict(source=src,sourceStart=a,sourceEnd=b,outputStart=c,outputEnd=d,role=role,sha256=hashlib.sha256(f.read_bytes()).hexdigest()))
add('media/opening-check.png',0,4.2,0,4.2,'中文核对信息卡')
add('素材库/海运港口（剪辑/9.mp4',0,2.4,4.2,6.6,'跨境渠道示意',True)
add('picture-base.mp4',6.6,11.9,6.6,11.9,'通报信息卡')
add('media/can-bottom.mp4',0,7.6,11.9,19.5,'罐底示意动画')
add('media/onscreen-card.png',0,3.066667,19.5,22.566667,'端内处置核对信息卡')
add('素材库/万物荟工厂/工厂竖屏素材/26.10.30/操作机器2.mp4',0,3,22.566667,25.566667,'生产流程示意',True)
add('素材库/万物荟工厂/工厂竖屏素材/26.10.30/瓶盖+瓶子流水线.mov',0,2.233333,25.566667,27.8,'包装流程示意',True)
add('素材库/万物荟工厂/工厂竖屏素材/26.10.30/瓶子正位.mp4',0,3.333333,27.8,31.133333,'理瓶流程示意',True)
add('素材库/三个证书/产品检查证书.png',0,4.233333,31.133333,35.366667,'自有项目证书标题特写',True)
(p/'镜头清单.json').write_text(json.dumps({'镜头':sc},ensure_ascii=False,indent=2)+'\n','utf8');(p/'shots.json').write_text(json.dumps(sc,ensure_ascii=False,indent=2)+'\n','utf8')

chart=json.loads((p/'picture-plan.json').read_text('utf8'));chart['frames']=1061;chart['forms']=['custom-timeline'];chart['assets']=[{'kind':'sha256','value':x['sha256']} for x in sc];(p/'picture-plan.json').write_text(json.dumps(chart,ensure_ascii=False,indent=2)+'\n','utf8')
