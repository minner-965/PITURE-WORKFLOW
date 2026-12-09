"""Final local QR/all-frame and sampled on-screen text QA for one project."""
import asyncio,json,os,subprocess,sys,tempfile
from pathlib import Path
import batch
sys.path.insert(0,str(batch.ROOT/'tools'))
import check_film_text as q

def verify(ep,allow_revision=False):
    ep=Path(ep)
    if (ep/'修订中').exists() and not allow_revision:raise ValueError('工程已标修订中，暂停自动交付')
    film=ep/'成片.mp4';proof=batch.read(ep/'验收.json');sha=batch.digest(film)
    if sha!=proof.get('filmSHA256') or batch.digest(ep/'成片.srt')!=proof.get('srtSHA256'):raise ValueError('视频或字幕哈希与验收不符')
    timing=batch.read(ep/'timing.json');first=timing.get('scenes',[{}])[0];duration=float(first.get('end',0))-float(first.get('start',0))
    cue=timing.get('cues',[{}])[0];voice_end=float(cue.get('voiceEnd',timing.get('opener',999)))
    if voice_end>3.01:raise ValueError(f'首句有声截止 {voice_end:.2f} 秒超过三秒')
    subtitle=(ep/'成片.srt').read_text(encoding='utf-8-sig')
    if q.candidates(subtitle.splitlines()):raise ValueError('字幕含网址或扫码引导')
    html=ep/'film'/'index.html';parser=q.ScreenText()
    if not html.is_file():raise ValueError('缺少实际布局文件')
    parser.feed(html.read_text(encoding='utf8'))
    if q.candidates(parser.lines):raise ValueError('布局文本含网址或扫码引导')
    seconds=q.sampled_frames(ep,float(proof['duration']),float(proof['fps']))
    qa=ep/'worker-qa';qa.mkdir(exist_ok=True)
    qr=qa/'qr.json';script=batch.WECHAT/'work/customs-work-20261130/QA/scan_all_frames.py'
    env=dict(os.environ,PYTHONPATH=str(batch.WECHAT/'work/customs-work-20261130/sources/qr-decoder'))
    subprocess.run([str(batch.PY),'-B','-X','utf8',str(script),str(film),str(qr)],env=env,check=True)
    scan=batch.read(qr)
    if scan.get('sha256')!=sha or not scan.get('decoded_frames') or scan.get('qr_hits'):raise ValueError('二维码扫描未通过')
    declared=scan.get('declared_frames')
    if declared not in (None,'N/A') and int(declared)!=scan['decoded_frames']:raise ValueError('二维码扫描帧不完整')
    with tempfile.TemporaryDirectory(dir=qa,prefix='ocr-') as work:
        scratch=Path(work);pattern='+'.join(f'eq(n,{n})' for n in seconds)
        subprocess.run([str(q.FFMPEG),'-nostdin','-v','error','-i',str(film),'-an','-vf',f"select='{pattern}',scale=810:-2",'-fps_mode','vfr','-q:v','2',str(scratch/'%03d.jpg')],check=True)
        images=sorted(scratch.glob('*.jpg'))
        if len(images)!=len(seconds):raise ValueError('实帧抽样数不符')
        result=asyncio.run(q.read_frames(images));hits=[{'frame':n,'lines':q.candidates(f['lines'])} for n,f in zip(seconds,result['frames']) if q.candidates(f['lines'])]
    if hits:raise ValueError('抽帧文字识别出疑似网址或扫码提示')
    record={'filmSHA256':sha,'qr_decoded_frames':scan['decoded_frames'],'qr_hits':0,'ocr_sampled_frames':seconds,'ocr_candidate_hits':hits,'subtitle_and_layout_checked':True,'first_scene_seconds':duration,'first_voice_end_seconds':voice_end,'humanListening':False,'humanVisualReview':False}
    batch.write(qa/'验收.json',record);return record
