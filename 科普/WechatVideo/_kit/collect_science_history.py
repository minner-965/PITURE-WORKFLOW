import json, subprocess, sys, hashlib, sqlite3
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parent))
from science_fingerprints import fingerprint, audio
root=Path(__file__).resolve().parents[2]; series=root/'WechatVideo/work/account-series/2025-2026'
out=series/'科普创作登记-采集候选.json'; folder=root/'矩阵成片/02-公众号科普'
db=sqlite3.connect(root/'矩阵制片/交付记录.sqlite3')
lookup={name:(channel,key,sha) for channel,key,name,sha in db.execute('select channel,id,name,sha from films')}; db.close()

rows=[]
for video in sorted(folder.glob('*.mp4')):
 record={'video':str(video),'delivery':lookup.get(video.name),'status':'pending'}
 try:
  with video.open('rb') as f: record['sha256']=hashlib.file_digest(f,'sha256').hexdigest()
  record['visual']=fingerprint(video, ffmpeg=str(root/'WechatVideo/work/hyperframes-tools/ffmpeg/bin/ffmpeg.exe'), ffprobe=str(root/'WechatVideo/work/hyperframes-tools/ffmpeg/bin/ffprobe.exe')); record['audio']=audio(video, ffmpeg=str(root/'WechatVideo/work/hyperframes-tools/ffmpeg/bin/ffmpeg.exe'))
  record['music_mapping']='未核实';record['status']='extracted_requires_review'
 except Exception as e: record['status']='error';record['error']=repr(e)
 rows.append(record); out.write_text(json.dumps({'incomplete':True,'records':rows},ensure_ascii=False),encoding='utf8')
print('records',len(rows))

