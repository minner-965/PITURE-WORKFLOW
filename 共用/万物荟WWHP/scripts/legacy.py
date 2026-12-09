"""按 01、02 原工程找回可播放版本，逐项对照当时的导出报告。"""
from pathlib import Path
import os,sys,shutil,subprocess
from where import KIT,RUN,WORK,FF,PY,read_json,write_json,sha,environment
def recover(codes):
    sys.path.insert(0,str(WORK))
    from produce_final import export_picture,validate
    meta=read_json(KIT/'records/早期定稿音轨.json')
    out=RUN/'早期成片复原';out.mkdir(parents=True,exist_ok=True)
    helper=KIT/'factory/work/migration_factory/runtime/recover-picture.py'
    subprocess.run([PY,'-B','-X','utf8',helper,*codes,'--project',RUN/'factory','--bin',FF.parent,'--output',out/'画面轨'],env=environment(),check=True)
    rules=read_json(WORK/'制作规则.json')
    for code in codes:
        src=WORK/'production'/code
        stage=out/'工作'/code;stage.mkdir(parents=True,exist_ok=True)
        shutil.copytree(src/'graphics',stage/'graphics',dirs_exist_ok=True)
        old=read_json(src/'delivery.json');cards=read_json(src/'layout.json')
        row=next(k for k in meta if k['episode']==code and k['bundle_file'].endswith('/发布版混音.wav'))
        mix=KIT/row['bundle_file']
        if sha(mix)!=row['sha256']:raise RuntimeError('历史混音校验失败')
        shutil.copy2(mix,stage/'mix.wav')
        visual=out/'画面轨'/f'{code}-历史画面轨.mp4'
        candidate=stage/'待核对.mp4'
        export_picture(code,visual,cards,stage,candidate)
        result=validate(code,candidate,visual,stage,cards,rules)
        fields=['seconds','frames','captions','min_caption_match','integrated_lufs','true_peak_dbtp','aac_correlation']
        report=dict(code=code,original_filename=Path(old['file']).name,old_bytes=old['bytes'],new_bytes=candidate.stat().st_size,
            original_master_hash_recorded=False,sha256=sha(candidate),validation={k:{'original':old[k],'restored':result[k]} for k in fields},
            picture_stream_sha256=read_json(WORK/'promo'/code/'verification.json')['encoded_video_hash'],retained_mix_sha256=row['sha256'])
        if any(old[k]!=result[k] for k in fields[:3]):raise RuntimeError('原片时长、帧数或字幕数量不同')
        write_json(out/f'{code}-复原核对.json',report)
        final=out/Path(old['file']).name;os.replace(candidate,final)
        print(code,'复原完成',report['new_bytes'],report['sha256'],flush=True)