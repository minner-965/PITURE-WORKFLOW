"""Controlled per-project still-render fallback using existing worker locks and QA."""
import argparse,json,os,subprocess,sys,uuid,shutil
from fractions import Fraction
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent;sys.path.insert(0,str(ROOT));import batch,local_worker,worker_qa
NODE=batch.WECHAT/'_kit/runtime/node/bin/node.exe';RENDER=ROOT/'tools/offline_stills_render.cjs';PROBE=batch.WECHAT/'work/hyperframes-tools/ffmpeg/bin/ffprobe.exe'
ALLOWED={'four-17e9beaffb67eb04da7a','four-c46ca48ff02b608809e0','four-955d885b4db486df7924'}
def render(ep):
    ep=Path(ep);target=ep/'picture.mp4';tmp=ep/('picture.offline-'+uuid.uuid4().hex+'.mp4')
    if target.exists():
        backup=ep/'picture-before-visual-fix.mp4'
        if not backup.exists():shutil.copy2(target,backup)
    log=ep/'offline-render.log'
    with log.open('w',encoding='utf8') as out:
        run=subprocess.run([str(NODE),str(RENDER),str(ep),str(tmp)],stdout=subprocess.PIPE,stderr=out,text=True,encoding='utf8',timeout=1800,check=True)
    info=json.loads(run.stdout.strip().splitlines()[-1]);timing=batch.read(ep/'timing.json');expect=round(float(timing['duration'])*30)
    raw=subprocess.check_output([str(PROBE),'-v','error','-count_frames','-select_streams','v:0','-show_entries','stream=width,height,r_frame_rate,nb_read_frames','-of','json',str(tmp)],text=True,encoding='utf8')
    stream=json.loads(raw)['streams'][0]
    if (int(stream['width'])!=1080 or int(stream['height'])!=1920 or Fraction(stream['r_frame_rate'])!=30 or int(stream['nb_read_frames'])!=expect or info['frames']!=expect or any(n<=0 for n in info['scene_frames']) or len(info['scene_midpoint_sha256'])!=len(timing['scenes'])):raise ValueError('离线后备画面技术校验失败')
    os.replace(tmp,target);batch.write(ep/'offline-render-validation.json',{'renderer':'puppeteer-core 25.18.1 / Chrome headless CDP pipe / FFmpeg','network':'blocked','frame_checks':info,'probe':stream})
    return target

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--id',required=True,choices=sorted(ALLOWED));ap.add_argument('--slot',type=int,required=True,choices=range(1,9));ap.add_argument('--render-only',action='store_true');a=ap.parse_args();ep=ROOT/'batch-projects'/a.id
    if not (ep/'修订中').is_file():raise ValueError('需先明确标记项目独占修订')
    with local_worker.slot_lock(a.slot),batch.episode_lock(ep):
        rows,issues=batch.rows_now();item=next(x for x in rows if x['id']==a.id)
        if not batch.verified_cached_takes(ep,batch.read(ep/'plan.json')):raise ValueError('音频缓存未完整校验，后备渲染不触发重新配音')
        audio=batch.digest(ep/'narration.wav');oldfilm=ep/'成片.mp4';backup=ep/'成片-before-visual-fix.mp4'
        if oldfilm.exists() and not backup.exists():shutil.copy2(oldfilm,backup)
        original=batch.render_picture;batch.render_picture=render
        try:batch._render_unlocked(ep,item)
        finally:batch.render_picture=original
        if batch.digest(ep/'narration.wav')!=audio:raise ValueError('旁白哈希发生变化')
        qa=worker_qa.verify(ep,allow_revision=True)
        if a.render_only:
            batch.write(ep/'worker-qa'/'验收.json',qa)
            print(json.dumps({'status':'rendered_review_pending','id':a.id,'film':str(ep/'成片.mp4'),'sha256':batch.digest(ep/'成片.mp4')},ensure_ascii=False))
            return
        with local_worker.archive_lock():
            subprocess.run([str(batch.PY),'-X','utf8',str(batch.MATRIX/'delivery.py'),'single',str(ep)],check=True,env=dict(os.environ,WW_ALLOW_REVISION_ID=a.id))
            qa['localDelivery']=True;batch.write(ep/'worker-qa'/'验收.json',qa)
            (ep/'修订中').unlink()
            subprocess.run([str(batch.PY),'-X','utf8',str(ROOT/'collect_ordered_films.py')],check=True)
            subprocess.run([str(batch.PY),'-X','utf8',str(ROOT/'refresh_article_index.py')],check=True)
        print(json.dumps({'status':'local_delivery_verified_human_review_pending','id':a.id,'film':str(ep/'成片.mp4'),'sha256':batch.digest(ep/'成片.mp4'),'qa':str(ep/'worker-qa/验收.json')},ensure_ascii=False))
if __name__=='__main__':main()
