"""Verify local candidate clips for caption/watermark and actual food visuals."""
from runtime_paths import path as runtime_path
import hashlib
import json
import os
import subprocess
import time
from pathlib import Path
from store import DATA, BIN, atomic, sha, settings
from factory_product_scope import MIN_SHOT_SECONDS, eligible, owned_context
from factory_replenish import _registration_lock
from network_shots import vet_production_shot
from visual_index import connect

OWN=Path(str(runtime_path('media_library') / '万物荟工厂')).resolve()
NETWORK=Path(str(runtime_path('media_library') / '网络素材（抖音）'))
EVIDENCE=Path(os.environ.get('MIXCUT_VISUAL_REPORT_DIR',str(DATA)))

def run():
    index_path=DATA/'食品生产素材内容核查.json'
    rows=json.loads(index_path.read_text('utf-8-sig'))['items']
    # Each clip SHA is processed once, including multiple scenes per parent.
    candidates=[]; seen=set()
    for r in sorted(rows,key=lambda x:(not str(x.get('file','')).replace('\\','/').startswith(str(OWN).replace('\\','/')),
                                        '胶囊' not in str(x.get('description','')))):
        p=Path(r.get('file','')); description=str(r.get('description') or '')
        requested_kind=os.environ.get('MIXCUT_VISUAL_KIND','')
        is_owned=p.resolve().is_relative_to(OWN)
        if requested_kind=='owned' and not is_owned:continue
        if requested_kind=='external' and is_owned:continue
        if not p.is_file():continue
        if r.get('scope_status') in ('异业','食品用途待核','AI生成','非工厂场景','非四剂型','待逐镜核验'):continue
        prior_cleanup=(r.get('automatic_verification') or {}).get('cleanup') or {}
        prior_verified=prior_cleanup.get('verification_passed') is True and prior_cleanup.get('output_sha256') == r.get('sha256')
        if not (eligible(r) or r.get('reviewed') is True or prior_verified):continue
        try: duration=float(r['end'])-float(r.get('start',0))
        except (KeyError,TypeError,ValueError):continue
        if r['sha256'] in seen or duration>12 or duration<MIN_SHOT_SECONDS:continue
        seen.add(r['sha256']);candidates.append((r,p,duration))
    EVIDENCE.mkdir(parents=True,exist_ok=True)
    progress_file=EVIDENCE/'本地清洁候选进度.json'
    try: results=json.loads(progress_file.read_text('utf8'))
    except (OSError,ValueError): results=[]
    # Only completed work under the current shared policy suppresses a retry.
    from shot_cleanup import POLICY
    completed={x['source_sha256'] for x in results
               if x.get('status')=='usable' and (x.get('cleanup') or {}).get('policy')==POLICY}
    candidates=[x for x in candidates if x[0]['sha256'] not in completed]
    for index,(row,path,duration) in enumerate(candidates,1):
        started=time.monotonic();digest=sha(path);kind='owned' if path.resolve().is_relative_to(OWN) else 'external';source_parent=row.get('original_sha256') or digest
        output=(OWN/'本地干净候选'/digest) if kind=='owned' else (NETWORK/'本地干净候选'/digest)
        item={'source':str(path),'source_sha256':digest,'parent_sha256':source_parent,'status':'rejected'}
        try:
            if digest!=row['sha256']:raise ValueError('源素材 SHA 已变化')
            context=owned_context(path) if kind=='owned' else row.get('factory_context')
            raw={'file':str(path),'sha':digest,'id':digest+'@0','start':0.,'end':duration,
                 'text':row['description'],'factory_context':context}
            observed, proof, before = vet_production_shot(raw, output, query=row['description'])
            file=Path(observed['file']);out_sha=observed['sha'];duration=observed['end']
            visual=observed['visual_evidence'];frames=[]
            for sec,answer in zip(visual['frames'],visual['answers']):
                image=subprocess.check_output([str(runtime_path('ffmpeg')),'-nostdin','-v','error','-ss',str(sec),'-i',str(file),'-frames:v','1','-vf','scale=384:384:force_original_aspect_ratio=decrease','-f','image2pipe','-c:v','mjpeg','-'],stderr=subprocess.PIPE,timeout=60)
                frames.append({'seconds':sec,'frame_sha256':hashlib.sha256(image).hexdigest(),'text':answer,'question':visual['question']})
            side={'file':str(file),'sha256':out_sha,'source':str(path.resolve()),'source_sha256':digest,'source_start_seconds':proof['start_seconds'],'source_end_seconds':proof['end_seconds']}
            atomic(file.with_name(file.stem+'来源.json'),json.dumps(side,ensure_ascii=False,indent=2))
            entry={**row,'file':str(file),'sha256':out_sha,'start':0.,'end':duration,
                   'automatic_verification':{'visual':visual,'before_cleanup':before,'cleanup':proof},
                   'factory_context':context,
                   'dosage_tags':observed.get('dosage_tags',[]),
                   'stage_tags':observed.get('stage_tags',[]),
                   'process_tags':observed.get('process_tags',[]),
                   'original_sha256':source_parent,'original_offset':float(row.get('original_offset',0))+proof['start_seconds'],
                   'reviewed':False}
            if not eligible(entry): raise ValueError('当前清理和范围检查未通过')
            with _registration_lock():
                inventory=json.loads(index_path.read_text('utf-8-sig'))
                if not any(x.get('sha256')==out_sha for x in inventory['items']):
                    inventory['items'].append(entry);atomic(index_path,json.dumps(inventory,ensure_ascii=False,indent=2))
            with connect() as db:
                db.execute('INSERT OR REPLACE INTO observations(sha,start,end,path,source_kind,previous_description,frames_json,status,reason,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)',
                    (out_sha,0.,duration,str(file),kind,row['description'],json.dumps(frames,ensure_ascii=False),'observed','',str(time.time())))
                db.execute('INSERT OR IGNORE INTO aliases VALUES (?,?)',(out_sha,str(file)));db.commit()
            item.update(status='usable',file=str(file),sha256=out_sha,visual=visual,cleanup=proof)
        except Exception as exc:item['reason']=str(exc) or type(exc).__name__
        item['seconds']=round(time.monotonic()-started,2);results.append(item)
        progress_file.write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf8')
        print(json.dumps({'index':index,'total':len(candidates),'status':item['status'],'source':str(path),'reason':item.get('reason'),'seconds':item['seconds']},ensure_ascii=False),flush=True)

if __name__=='__main__':run()
