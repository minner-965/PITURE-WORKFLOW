"""Review short warehouse windows using existing cleanup and visual checks."""
from runtime_paths import path as runtime_path
import hashlib,json,math,subprocess
from pathlib import Path
from datetime import datetime,timezone
from store import DATA,BIN,sha,atomic
from visual_index import connect
from shot_cleanup import POLICY,probe
from network_shots import vet_production_shot
from benchmark_vision import paths
from factory_product_scope import MIN_SHOT_SECONDS, owned_context
from visual_semantics import extract

ROOT=Path(str(runtime_path('media_library') / '保税仓素材'))

def review(sources=None, *, wait_seconds=None):
    report_file=DATA/'保税仓逐镜核查.json'
    try:
        reports={row['source']:row for row in json.loads(report_file.read_text(encoding='utf-8-sig'))}
    except (OSError,ValueError,KeyError,TypeError):
        reports={}
    report=[]
    output=ROOT/'已审衍生'
    output.mkdir(parents=True,exist_ok=True)
    weights, projector = (sha(path) for path in paths()[1:])
    for source in sorted(sources if sources is not None else ROOT.glob('*.mp4')):
        digest=sha(source)
        prior=reports.get(str(source),{})
        windows=[]
        finished={(x.get('source_start'),x.get('source_end')):x for x in prior.get('windows',[])
                  if x.get('policy')==POLICY and x.get('status') in ('可用','跳过')
                  and not any(term in str(x.get('reason','')).lower()
                              for term in ('视频处理失败','timeout','timed out','显卡由','模型不可用'))}
        try:
            duration=probe(source)['duration']
            spans=[(float(start),min(start+4.,duration)) for start in range(0,math.ceil(duration),4)]
            spans=[(a,b) for a,b in spans if b-a>=MIN_SHOT_SECONDS]
            for start,end in spans:
                if (start,end) in finished:
                    windows.append(finished[(start,end)])
                    continue
                folder=output/digest/(f'{start:.3f}-{end:.3f}')
                folder.mkdir(parents=True,exist_ok=True)
                row={'source_start':start,'source_end':end,'policy':POLICY}
                try:
                    length=end-start;clip=folder/'window.mp4'
                    subprocess.run([str(runtime_path('ffmpeg')),'-nostdin','-v','error','-y','-ss',str(start),'-i',str(source),'-t',str(length),'-an','-c:v','libx264','-preset','veryfast','-crf','20',str(clip)],check=True,timeout=180,capture_output=True)
                    clipsha=sha(clip)
                    atomic(clip.with_name(clip.stem+'来源.json'),json.dumps({'file':str(clip),'sha256':clipsha,'source':str(source),'source_sha256':digest,'source_start_seconds':start,'source_end_seconds':end},ensure_ascii=False,indent=2))
                    context=owned_context(source)
                    if not context: raise ValueError('保税仓来源路径无法确认')
                    raw={'file':str(clip),'sha':clipsha,'id':clipsha+'@0','start':0.,'end':length,
                         'text':'保税仓装卸和物流','factory_context':context}
                    verified, proof, before = vet_production_shot(raw, folder/'clean')
                    file=Path(verified['file']);clean_sha=verified['sha'];actual=verified['end']
                    visual=verified['visual_evidence'];times=visual['frames'];answers=visual['answers'];scope=visual['scope']
                    atomic(file.with_name(file.stem+'来源.json'),json.dumps({'file':str(file),'sha256':clean_sha,'source':str(clip),'source_sha256':clipsha,'source_start_seconds':proof['start_seconds'],'source_end_seconds':proof['end_seconds']},ensure_ascii=False,indent=2))
                    description=extract('；'.join(answers))['positive_description']
                    if not any(x in description for x in ('仓库','仓储','货架','货物','纸箱','堆放','搬运','叉车','集装箱')):raise ValueError('三帧未明确识别仓储或物流画面')
                    frames=[]
                    for sec,answer in zip(times,answers):
                        image=subprocess.check_output([str(runtime_path('ffmpeg')),'-nostdin','-v','error','-ss',str(sec),'-i',str(file),'-frames:v','1','-vf','scale=384:384:force_original_aspect_ratio=decrease','-f','image2pipe','-c:v','mjpeg','-'],timeout=60)
                        frames.append({'seconds':sec,'text':answer,'frame_sha256':hashlib.sha256(image).hexdigest(),'question':visual['question'],'model_sha256':weights,'projector_sha256':projector})
                    evidence=folder/'核验证据.json'
                    atomic(evidence,json.dumps({'source_kind':'warehouse','sha256':clean_sha,'source':str(source),'source_sha256':digest,'cleanup':proof,'before_cleanup':before,'visual_frames':frames,'factory_context':owned_context(source),'scope':scope},ensure_ascii=False,indent=2))
                    with connect() as db:
                        db.execute('INSERT OR REPLACE INTO observations(sha,start,end,path,source_kind,previous_description,frames_json,status,reason,updated_at,classification_json) VALUES(?,?,?,?,?,?,?,?,?,?,?)',(clean_sha,0.,actual,str(file),'warehouse','',json.dumps(frames,ensure_ascii=False),'observed','',datetime.now(timezone.utc).isoformat(),json.dumps({'scope':'仓储物流','use':'可用'},ensure_ascii=False)))
                        db.execute('INSERT OR REPLACE INTO verified_windows VALUES(?,?,?,?,?)',(clean_sha,0.,actual,str(evidence),sha(evidence)))
                        db.execute('INSERT OR IGNORE INTO aliases VALUES (?,?)',(clean_sha,str(file)));db.commit()
                    row.update(status='可用',file=str(file),frames=frames,scope=scope)
                except Exception as exc:row.update(status='跳过',reason=str(exc) or type(exc).__name__)
                windows.append(row)
                reports[str(source)]={'source':str(source),'status':'核查中','source_sha256':digest,'windows':windows,'previous':prior}
                atomic(report_file,json.dumps(list(reports.values()),ensure_ascii=False,indent=2))
            usable=[x for x in windows if x['status']=='可用']
            report.append({'source':str(source),'status':'可用' if usable or prior.get('status')=='可用' else '跳过','windows':windows,'previous':prior})
        except Exception as exc:report.append({'source':str(source),'status':'跳过','reason':str(exc) or type(exc).__name__,'windows':windows,'previous':prior})
        report[-1].update(source_sha256=digest,policy=POLICY)
        reports[str(source)]=report[-1]
        atomic(report_file,json.dumps(list(reports.values()),ensure_ascii=False,indent=2))
    return report
if __name__=='__main__':print(json.dumps(review(),ensure_ascii=False))
