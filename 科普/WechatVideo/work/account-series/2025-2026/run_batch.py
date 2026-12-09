"""Resume each publisher at its first unreleased article, with a single local speech/render lane."""
from contextlib import contextmanager
from datetime import datetime, timedelta
import hashlib
import json
import msvcrt
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from editor import make, repair_company_closing
from material import archive, article_material, produced, read, scope
from voice_profile import accepted,episode_studio,settings,signature,voice_directory
import brand_editor

work=scope.parents[1]
queue=scope/'公众号制作队列.json'
progress=scope/'制片运行.json'
pwsh=Path.home()/'.cache/codex-runtimes/codex-primary-runtime/dependencies/native/powershell/pwsh.exe'
bundled=scope.parents[2]/'_kit/runtime/native/powershell/pwsh.exe'
if bundled.is_file():
    pwsh=bundled
env=dict(os.environ,PYTHONUTF8='1',PYTHONPATH=str(work/'revision-tools/pylib'))

def write(path,value):
    temp=path.with_suffix('.write')
    temp.write_text(json.dumps(value,ensure_ascii=False,indent=2),'utf8')
    os.replace(temp,path)

def state(stage, account='', row=None, **extra):
    row=row or {}
    write(progress,dict(stage=stage,account=account,number=row.get('序号'),title=row.get('标题'),
                        updated=datetime.now().astimezone().isoformat(timespec='seconds'),pid=os.getpid(),**extra))

@contextmanager
def exclusive(path):
    with path.open('a+b') as handle:
        if handle.tell()==0:
            handle.write(b'0');handle.flush()
        handle.seek(0)
        msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
        try:
            yield
        finally:
            handle.seek(0)
            msvcrt.locking(handle.fileno(),msvcrt.LK_UNLCK,1)

def checked(ep):
    from voice_profile import archived_delivery
    if (ep/'verified.json').is_file() and (ep/'delivery.json').is_file():
        proof=read(ep/'verified.json');delivery=read(ep/'delivery.json')
        if archived_delivery(ep) and accepted(delivery['source'],proof):return True
        if proof.get('edition',{}).get('selection')=='科普逐篇创作-v1' and accepted(delivery['source'],proof):
            sys.path.insert(0,str(scope.parents[2]/'_kit'))
            from science_history import require_delivery
            require_delivery(Path(delivery['file']))
            return True
    # Batch must not skip a changed, removed or invalid insert manifest.
    from motion_shots import prepare
    try:
        _, fingerprint = prepare(ep)
        proof_file = ep/'verified.json'
        recorded = read(proof_file).get('motionCanvasFingerprint', 'none') if proof_file.exists() else 'none'
        if fingerprint != recorded: return False
    except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError):
        return False
    if not (ep/'verified.json').exists() or not (ep/'delivery.json').exists():
        return False
    proof=read(ep/'verified.json')
    delivery=read(ep/'delivery.json')
    if not accepted(delivery['source'],proof) or not brand_editor.current(ep,proof):return False
    path=Path(delivery['file'])
    captions=path.with_suffix('.srt')
    pending=ep/'encode'/path.name
    if not path.is_file() or path.stat().st_size!=proof['size']:
        if pending.is_file() and pending.stat().st_size==proof['size']:
            if pending.with_suffix('.srt').is_file():
                os.replace(pending.with_suffix('.srt'),captions)
            if not captions.is_file():
                return False
            os.replace(pending,path)
    return path.is_file() and path.stat().st_size==proof['size'] and proof['video']==path.name and captions.is_file()

def refresh():
    subprocess.run([sys.executable,str(scope.parent/'chronicle/update-queue.py')],env=env,check=True,stdout=subprocess.DEVNULL)

def video_dir(account,row):
    stem='white' if account=='跨境白皮书' else 'inspection'
    return scope/f'{stem}-{row["序号"]:03d}'

def voice_ready(ep):
    if not (ep/'plan.json').is_file(): return False
    directory=voice_directory(ep)
    manifest=directory/'voice-manifest.json'
    if not manifest.is_file():
        return False
    v=read(manifest)
    lines=(ep/'source-lines.txt').read_text('utf-8-sig').splitlines()
    repairs=read(ep/'voice-retakes.json') if (ep/'voice-retakes.json').exists() else {}
    prompts=read(ep/'voice-pronunciation.json') if (ep/'voice-pronunciation.json').is_file() else {}
    takes_match=all(t.get('retake',0)==repairs.get(str(i),0) and t.get('ttsPrompt',t.get('text'))==prompts.get(str(i),t.get('text')) for i,t in enumerate(v['takes'],1))
    model_ok=v.get('provider')=='cosyvoice-cli' and v.get('signature')==signature(ep=ep)
    if not (takes_match and model_ok and [t['text'] for t in v['takes']]==lines):
        return False
    for i,take in enumerate(v['takes'],1):
        wav = directory / f'line_{i}.wav'
        if not wav.is_file() or hashlib.sha256(wav.read_bytes()).hexdigest() != take.get('audioSHA256'):
            return False
    return True

def command(ep,name,args,timeout):
    with (ep/name).open('ab') as f:
        p=subprocess.run(args,cwd=scope,env=env,stdout=f,stderr=subprocess.STDOUT,timeout=timeout,creationflags=subprocess.CREATE_NO_WINDOW)
    if p.returncode:
        raise RuntimeError(f'{name} (exit {p.returncode})')

def other_voice(ep):
    lock=ep/'voice.lock'
    if lock.is_file():
        with lock.open('r+b') as handle:
            try:
                msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
            except OSError:
                return True
            handle.seek(0)
            msvcrt.locking(handle.fileno(),msvcrt.LK_UNLCK,1)
    # Adoption of a voice job launched before this durable queue was installed.
    marker=scope/'首批配音进程.json'
    if not marker.exists() or ep.name not in ('white-001','inspection-001'):
        return False
    owner=read(marker)
    if owner.get('retired'):
        return False
    import ctypes
    k=ctypes.WinDLL('kernel32',use_last_error=True)
    handle=k.OpenProcess(0x100000,False,int(owner['pid']))
    if not handle:
        return False
    try:
        return k.WaitForSingleObject(handle,0)==258
    finally:
        k.CloseHandle(handle)

def produce(account,row,ep):
    sys.path.insert(0,str(scope.parents[2]/'_kit'))
    from science_workflow import visual_project
    visual_project(ep)
    ep.mkdir(parents=True,exist_ok=True)
    published=read(archive/row['归档'])
    source=article_material(published)
    if source['preview']:
        return True
    fingerprint=hashlib.sha256(source['text'].encode()).hexdigest()
    planfile=ep/'plan.json'
    existing=read(planfile) if planfile.is_file() else {}
    source_ok=existing.get('articleSHA256')==fingerprint and (
        not brand_editor.applies(account,row) or existing.get('editorialBrief',{}).get('version')==brand_editor.VERSION)
    if brand_editor.company_only(account,row['序号']):
        source_ok=source_ok and existing.get('publicBrand',{}).get('policy')==brand_editor.BRAND_RULE['版本']
    retention=brand_editor.retention_rule(account,row['序号'])
    if retention and not existing.get('retentionBrief'):
        source_ok=source_ok and existing.get('editorialBrief',{}).get('retentionVersion')==retention['版本']
    lead=brand_editor.lead_rule(account,row['序号'])
    if lead:
        source_ok=source_ok and existing.get('editorialBrief',{}).get('leadVersion')==lead['版本']
    revision=ep/'改稿要求.json'
    if not source_ok or revision.exists():
        state('提炼原文与核对引用',account,row)
        hint=read(revision)['hint'] if revision.exists() else ''
        write_copy = repair_company_closing if existing and revision.exists() else make
        write_copy(ep,row,account,hint)
        revision.unlink(missing_ok=True)
    state('按本篇原文选型、配音及核对历史作品',account,row)
    command(ep,'batch-render.log',[str(pwsh),'-NoProfile','-File',str(scope/'render.ps1'),'-Episode',ep.name,'-Resume'],14400)
    if not checked(ep):
        raise ValueError('成片尚未通过音画与逐篇创作核验')
    state('成片已核验',account,row,file=read(ep/'delivery.json')['file'])
    return True

def run():
    failures_path=scope/'制片复查.json'
    failures=read(failures_path) if failures_path.exists() else {}
    # A child recording can survive a queue restart. Adopt its completed takes before
    # allocating the single local speech lane to either publisher.
    for guard in scope.glob('*/voice.lock'):
        ep=guard.parent
        while other_voice(ep):
            plan=read(ep/'plan.json') if (ep/'plan.json').is_file() else {}
            state('接续本地旁白录音',plan.get('account',''),{'序号':plan.get('number'),'标题':plan.get('originalTitle')})
            time.sleep(8)
    while True:
        refresh()
        batches=read(queue)
        if failures:
            finished={r.get('原文') for b in batches.values() for r in b['文章'] if produced(r) or r['状态']=='付费跳过'}
            resolved=finished.intersection(failures)
            if resolved:
                for source in resolved:
                    del failures[source]
                write(failures_path,failures)
        total=sum(b['记录数'] for b in batches.values())
        done=0;skipped=0;front=[]
        for account,batch in batches.items():
            rows=batch['文章']
            done+=sum(1 for row in rows if produced(row))
            skipped+=sum(1 for row in rows if row['状态']=='付费跳过')
            row=next((r for r in rows if not produced(r) and r['状态']!='付费跳过'),None)
            if row:
                day_ready=all(r.get('时间') for r in rows if r['日期']==row['日期'])
                front.append((row['日期'],row.get('时间') or '',account,row,day_ready))
        limit_file=scope/'制片批次.json'
        if limit_file.is_file():
            limit=read(limit_file)
            baseline=set(limit['previouslyPublished'])
            current=[r for b in batches.values() for r in b['文章'] if r.get('成片') and r['原文'] not in baseline]
            if len(current)>=limit['requested']:
                by_source={r['原文'] for r in current}
                target=limit.get('plannedSources') or [r['原文'] for r in sorted(current,key=lambda r:(r['日期'],r.get('时间',''),r['序号']))[:limit['requested']]]
                if len(target)!=limit['requested'] or not set(target)<=by_source:
                    raise ValueError('本批次的成片与预定原文清单不一致，请核对断点')
                limit['published']=target
                limit['status']='complete'
                write(limit_file,limit)
                state('本批成片全部已核验',requested=limit['requested'],batchCompleted=len(limit['published']),
                      completed=done,paidSkipped=skipped,total=total)
                return
        if done+skipped==total and total:
            state('全部免费成片已核验',completed=done,paidSkipped=skipped,total=total)
            return
        if shutil.disk_usage(scope).free<2*1024**3:
            state('等待足够磁盘空间',completed=done,paidSkipped=skipped,total=total)
            time.sleep(60);continue
        waiting=False
        # Earlier publications hold their place even while a source or a render is retried.
        for _,_,account,row,day_ready in sorted(front,key=lambda t:t[:3])[:1]:
            if not day_ready or not row.get('内容原文'):
                continue
            ep=video_dir(account,row)
            writing_block=ep/'编稿待处理.json'
            revision=ep/'改稿要求.json'
            if writing_block.is_file() and (not revision.is_file() or revision.stat().st_mtime_ns<=writing_block.stat().st_mtime_ns):
                state('待处理',account,row,detail=read(writing_block)['原因'])
                return
            failure=failures.get(row['原文'])
            if failure and datetime.fromisoformat(failure['next'])>datetime.now():
                continue
            try:
                if checked(ep):
                    refresh()
                elif not produce(account,row,ep):
                    waiting=True
                    break
                failures.pop(row['原文'],None);write(failures_path,failures)
                break
            except Exception as err:
                from writing_model import WritingWaitError
                if isinstance(err, WritingWaitError):
                    state('等待写作模型',account,row,detail=str(err))
                    time.sleep(60)
                    waiting=True
                    break
                if str(err).startswith('待处理：') and writing_block.is_file():
                    state('待处理',account,row,detail=read(writing_block)['原因'])
                    return
                previous=failures.get(row['原文'],{})
                count=previous.get('attempts',0)+1
                detail=str(err)
                for name in ('build.log','verify.log','voicestudio-batch.log'):
                    log=ep/name
                    if log.exists() and log.stat().st_size:
                        lines=log.read_text('utf-8-sig',errors='replace').splitlines()[-55:]
                        cause=next((line for line in reversed(lines) if line.startswith(('ValueError:','AssertionError:','RuntimeError:'))),None)
                        if lines: detail+=' | '+(cause or lines[-1])[-240:]
                scene=re.search(r'Scene (\d+): The recognized voice',detail)
                if scene:
                    changes=ep/'voice-retakes.json'
                    retakes=read(changes) if changes.exists() else {}
                    label=scene[1];retakes[label]=retakes.get(label,0)+1
                    write(changes,retakes)
                if '上次草稿需要调整' in str(err):
                    reason=str(err).split('上次草稿需要调整：')[-1][:150]
                    write(ep/'改稿要求.json',dict(hint=f'第{count+1}次复查。{reason} 换用其他原文事实，逐镜写完整句。'))
                elif ('opening hook exceeds' in detail.lower() or '首句实录超出三秒' in detail) and (ep/'plan.json').exists():
                    hint='请把本篇的开场看点写成一句自然口语，让完整首句在三秒内读完。'
                    write(ep/'改稿要求.json',dict(hint=hint))
                elif count>=2 and (ep/'plan.json').exists() and any(s in detail for s in ('Unsupported symbol','Unknown Mandarin','Incomplete sentence')):
                    write(ep/'改稿要求.json',dict(hint='对较长的口播改用两个更短的自然句。需要读出的缩写用常见中文名称表达，正文中的专有名称和数字仍须准确。'))
                failures[row['原文']]=dict(attempts=count,number=row['序号'],account=account,title=row['标题'],
                    detail=detail,next=(datetime.now()+timedelta(minutes=min(90,4*count))).isoformat())
                write(failures_path,failures)
                state('已保留当前集断点',account,row,detail=detail)
        else:
            state('等待下一篇可制作的原文或复查',completed=done,paidSkipped=skipped,total=total,issues=len(failures))
            time.sleep(25)
        if waiting:
            time.sleep(8)

if __name__=='__main__':
    try:
        with exclusive(scope/'production.lock'):
            run()
    except OSError as exc:
        if exc.errno not in (13,36):
            raise
