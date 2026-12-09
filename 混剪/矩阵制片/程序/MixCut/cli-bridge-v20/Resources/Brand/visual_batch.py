"""Describe locally verified food-footage using a single persistent local model."""
from runtime_paths import path as runtime_path
import hashlib
import os
import json
import re
import sqlite3
import subprocess
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from store import DATA, BIN, sha, settings
from visual_index import connect
from factory_product_scope import eligible
from matching import catalog, excluded_factory_media
from benchmark_vision import Vision, paths
from visual_semantics import extract

OWN=Path(str(runtime_path('media_library') / '万物荟工厂')).resolve()
REPORT_DIR=Path(os.environ.get('MIXCUT_VISUAL_REPORT_DIR',str(DATA)))
QUESTION='仅按画面可直接看见的内容，简述物体、人物、动作；若看得清是软胶囊、硬胶囊、粉剂或片剂才说出，否则写剂型不确定。不要猜品牌、厂商、资质、产品用途，不读取文字。'
ACTION=re.compile('操作|混料|加料|装料|取样|输送|转运|称量|检验|巡检|核对|筛选|压片|灌装|封口|进料|出料|更衣|观察|记录|加工|流水线|抛光|喷洒|摆放|实验|穿戴|搅拌|滚动|填充|清洁|洗手|上料|旋盖|贴标|进出|行走|拿取|分装|冲洗')

def _specific(text):
    return bool(text and len(text.strip())>=6 and ACTION.search(text))

def classify(text):
    return {**extract(text),
            'scope':'适用','use':'待字幕核验','reason':'已核食品生产范围；最终选用仍需字幕与水印证明'}

def initialize(db, cfg):
    raw=json.loads((DATA/'食品生产素材内容核查.json').read_text('utf-8-sig'))['items']
    valid=[x for x in raw if eligible(x)]
    entries={}
    for row in valid:
        path=Path(row['file'])
        try:
            if not path.is_file() or sha(path)!=row['sha256'] or excluded_factory_media(path,row['sha256']):continue
            start,end=float(row.get('start',0)),float(row['end'])
            if end-start<.5:continue
            kind='owned' if path.resolve().is_relative_to(OWN) else 'external'
            entries.setdefault(row['sha256'],(row['sha256'],start,end,str(path),kind,str(row.get('description') or '')))
        except (OSError,ValueError,KeyError): continue
    own=catalog(db,cfg,include_ungrouped=True)
    for item in own.values():
        path=Path(item['file'])
        if not path.resolve().is_relative_to(OWN):continue
        entries.setdefault(item['sha'],(item['sha'],float(item['start']),float(item['end']),str(path),'owned',''))
    ordered=sorted(entries.values(),key=lambda x:(x[4]!='owned','胶囊' not in x[5],x[0]))
    with connect() as index:
        old_path=DATA/'network-shot-captions.sqlite3'
        if old_path.is_file():
            with sqlite3.connect(old_path.resolve().as_uri()+'?mode=ro',uri=True) as old:
                for digest,text in old.execute('SELECT sha,text FROM captions'):
                    index.execute('INSERT OR IGNORE INTO legacy_captions VALUES (?,?)',(digest,text))
        for digest,start,end,path,kind,description in ordered:
            status='existing_verified' if _specific(description) or index.execute('SELECT 1 FROM legacy_captions WHERE sha=?',(digest,)).fetchone() else 'pending'
            index.execute('INSERT OR IGNORE INTO observations(sha,start,end,path,source_kind,previous_description,status) VALUES(?,?,?,?,?,?,?)',
                          (digest,start,end,path,kind,description,status))
            index.execute('INSERT OR IGNORE INTO aliases VALUES (?,?)',(digest,path))
        index.execute("UPDATE observations SET status='existing_verified' WHERE status IN ('pending','retry') AND sha IN (SELECT sha FROM legacy_captions)")
        for digest,text,legacy in index.execute('SELECT o.sha,o.previous_description,coalesce(l.text,\'\') FROM observations o LEFT JOIN legacy_captions l ON o.sha=l.sha WHERE o.status=\'existing_verified\'').fetchall():
            index.execute('UPDATE observations SET classification_json=? WHERE sha=?',(json.dumps(classify(text+' '+legacy),ensure_ascii=False),digest))
        for digest,frames in index.execute("SELECT sha,frames_json FROM observations WHERE status='observed' AND classification_json='{}'").fetchall():
            index.execute('UPDATE observations SET classification_json=? WHERE sha=?',
                          (json.dumps(classify(' '.join(x.get('text','') for x in json.loads(frames))),ensure_ascii=False),digest))
        network=Path(str(runtime_path('media_library') / '网络素材（抖音）'))
        for path in network.rglob('*.mp4') if network.is_dir() else ():
            try:
                digest=sha(path)
                if digest in entries:index.execute('INSERT OR IGNORE INTO aliases VALUES (?,?)',(digest,str(path)))
            except OSError:continue
        index.commit()
        counts=dict(index.execute('SELECT status,count(*) FROM observations GROUP BY status').fetchall())
    return {'food_index_rows':len(raw),'food_eligible':len(valid),'owned_catalog_items':sum(Path(x['file']).resolve().is_relative_to(OWN) for x in own.values()),
            'selected_unique_sha':len(entries),'statuses':counts}

def run(db,cfg):
    REPORT_DIR.mkdir(parents=True,exist_ok=True)
    initial=initialize(db,cfg);print(json.dumps({'start':initial},ensure_ascii=False),flush=True)
    with connect() as index:
        queue=index.execute("SELECT sha,start,end,path,source_kind,previous_description FROM observations WHERE status IN ('pending','retry') ORDER BY CASE source_kind WHEN 'owned' THEN 0 ELSE 1 END, CASE WHEN previous_description LIKE '%胶囊%' THEN 0 ELSE 1 END, rowid").fetchall()
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({})); vision=Vision(opener)
    model_sha=sha(paths()[1]);projector_sha=sha(paths()[2]);started=time.monotonic()
    try:
        for n,(digest,a,b,path,kind,previous) in enumerate(queue,1):
            frames=[]; status='observed'; reason=''
            try:
                if sha(Path(path))!=digest:raise ValueError('素材内容已变化')
                times=[round(a+(b-a)*x,3) for x in (.12,.5,.88)]
                answers=vision.caption_shots({'path':path,'question':QUESTION},[{'frame_time':x} for x in times])
                if len(answers)!=3 or any(not str(x).strip() for x in answers):raise ValueError('三帧描述不完整')
                for sec,answer in zip(times,answers):
                    image=subprocess.check_output([str(runtime_path('ffmpeg')),'-nostdin','-v','error','-ss',str(sec),'-i',path,'-frames:v','1','-vf','scale=384:384:force_original_aspect_ratio=decrease','-f','image2pipe','-c:v','mjpeg','-'],stderr=subprocess.PIPE,timeout=60,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                    if not image:raise ValueError('画面抽帧为空')
                    frames.append({'seconds':sec,'frame_sha256':hashlib.sha256(image).hexdigest(),'text':answer,'model_sha256':model_sha,'projector_sha256':projector_sha,'question':QUESTION})
            except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as exc:
                status='retry';reason=str(exc) or type(exc).__name__
            with connect() as index:
                classification=classify(' '.join(x['text'] for x in frames))
                index.execute('UPDATE observations SET frames_json=?,status=?,reason=?,updated_at=?,classification_json=? WHERE sha=? AND start=? AND end=?',
                              (json.dumps(frames,ensure_ascii=False),status,reason,datetime.now(timezone.utc).isoformat(),json.dumps(classification,ensure_ascii=False),digest,a,b));index.commit()
                counts=dict(index.execute('SELECT status,count(*) FROM observations GROUP BY status'))
            progress={'processed':n,'total_pending':len(queue),'statuses':counts,'last_sha':digest,'last_status':status,
                      'last_reason':reason,'elapsed_seconds':round(time.monotonic()-started,2),'backend':getattr(vision,'backend',None)}
            (REPORT_DIR/'本地素材画面整理-进度.json').write_text(json.dumps(progress,ensure_ascii=False,indent=2),encoding='utf8')
            print(json.dumps(progress,ensure_ascii=False),flush=True)
    finally:vision.close()

if __name__=='__main__':
    from store import connect as store_connect
    connection=store_connect()
    try:run(connection,settings(connection))
    finally:connection.close()
