"""Thin, local-only process manager for the existing four-account worker."""
import json,msvcrt,os,subprocess,sys,time,uuid
from pathlib import Path
import click

BATCH=Path(r'F:\codex\WechatVideo\work\four-accounts-2025-2026')

def slots(batch):
    directory=batch/'production-feed'/'slots';directory.mkdir(parents=True,exist_ok=True)
    result=[]
    for n in range(1,17):
        with (directory/f'{n}.lock').open('a+b') as f:
            if f.tell()==0:f.write(b'0');f.flush()
            f.seek(0)
            try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1);active=False;f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
            except OSError:active=True
        try:info=json.loads((directory/f'{n}.json').read_text(encoding='utf8'))
        except (OSError,ValueError):info={}
        with (directory/f'{n}.guardian.lock').open('a+b') as f:
            if f.tell()==0:f.write(b'0');f.flush()
            f.seek(0)
            try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1);guardian=False;f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
            except OSError:guardian=True
        try:guard_info=json.loads((directory/f'{n}.guardian.json').read_text(encoding='utf8'))
        except (OSError,ValueError):guard_info={}
        borrow_file=directory/f'{n}.borrow'
        try:borrow_until=float(borrow_file.read_text(encoding='ascii'))
        except (OSError,ValueError):borrow_until=0
        borrowed=borrow_until>time.time()
        result.append({'slot':n,'active':active,'pid':info.get('pid') if active else None,'started':info.get('started') if active else None,'guardian_active':guardian,'guardian_pid':guard_info.get('pid') if guardian else None,'borrowed':borrowed,'borrow_until':borrow_until if borrowed else None})
    return result

def write_target(batch,requested,target):
    directory=batch/'production-feed';directory.mkdir(parents=True,exist_ok=True)
    tmp=directory/('.desired-'+uuid.uuid4().hex+'.json')
    try:
        tmp.write_text(json.dumps({'requested':requested,'target':target}),encoding='utf8')
        os.replace(tmp,directory/'desired-workers.json')
    finally:tmp.unlink(missing_ok=True)

def read_target(batch):
    try:return json.loads((batch/'production-feed'/'desired-workers.json').read_text(encoding='utf8'))
    except (OSError,ValueError):return {'requested':0,'target':0}

@click.group('production')
def production():
    """Start or inspect local resumable production workers."""

@production.command('status')
@click.option('--human',is_flag=True,help='显示便于阅读的本地进度')
@click.pass_context
def status(ctx,human):
    batch=Path(ctx.obj['batch']);history=batch/'production-feed'/'worker-log.jsonl';events=[]
    if history.is_file():
        for line in history.read_text(encoding='utf8').splitlines()[-2000:]:
            try:events.append(json.loads(line))
            except ValueError:pass
    live=[x for x in slots(batch) if x['slot']<=8 or x['active'] or x['guardian_active']]
    try:
        snapshot=json.loads((batch/'production-feed'/'activity.json').read_text(encoding='utf8'))
        activity={x['pid']:x for x in snapshot.get('activity',[])} if time.time()-snapshot.get('sampled_at',0)<75 else {}
    except (OSError,ValueError,TypeError):activity={}
    for slot in live:
        own=[e for e in events if e.get('pid')==slot.get('pid') and slot.get('active')]
        latest=own[-1] if own else {}
        slot['phase']=latest.get('phase',latest.get('event','unknown')) if slot.get('active') else 'idle'
        slot['article_id']=next((e.get('id') for e in reversed(own) if e.get('id')),None) if latest.get('event') in ('started','phase') else None
        slot['observed_activity']=activity.get(slot.get('pid'))
    manifest=batch.parents[1]/'outputs/公众号系列/2025-2026/四个新公众号按发布时间/成片顺序.json'
    try:prefix_count=len(json.loads(manifest.read_text(encoding='utf-8-sig')).get('films',[]))
    except (OSError,ValueError):prefix_count=None
    if human:
        labels={'voice_wait_or_record':'等待或录制配音','visual_render':'画面渲染或等待画面锁','local_qa':'本地二维码和文字核验','local_pipeline':'本地音画处理','prepare_materials':'准备原文分镜与素材','busy':'等待选择锁','slot_wait':'等待工位','idle':'等待新任务','feed_error':'来源刷新待重试','memory_wait':'等待内存恢复','plan_prepared':'分镜预备完成','started':'已开始','skipped':'待修或跳过'}
        click.echo('四号本地制片进度')
        click.echo('连续可核成片：'+(str(prefix_count) if prefix_count is not None else '清单暂不可用'))
        for x in live:
            active='临时借用' if x['borrowed'] else ('运行中' if x['active'] else ('守护等待工位' if x['guardian_active'] else '未启动'))
            observation=x.get('observed_activity') or {}
            sample=('；采样CPU活跃' if observation.get('working') else '；采样无有效工作') if observation else ''
            click.echo(f"工位{x['slot']}：{active}；{labels.get(x['phase'],x['phase'])}{sample}；文章 {x['article_id'] or '—'}；PID {x['pid'] or x['guardian_pid'] or '—'}")
        click.echo('机器核验与人工试听分别记录；本机运行，不代表线上发布。')
    else:click.echo(json.dumps({'slots':live,'continuous_film_count':prefix_count,'recent_events':events[-30:]},ensure_ascii=False))

@production.command('start')
@click.option('--jobs',type=click.IntRange(1,16),default=8)
@click.option('--interval',type=click.IntRange(60,3600),default=120)
@click.option('--from-position',type=click.IntRange(min=1),default=1)
@click.option('--adaptive',is_flag=True,hidden=True)
@click.pass_context
def start(ctx,jobs,interval,from_position,adaptive):
    batch=Path(ctx.obj['batch']);worker=batch/'local_worker.py';python=batch.parents[1]/'_kit/runtime/python/python.exe'
    if not worker.is_file() or not python.is_file():raise click.ClickException('本地 worker 或 Python 不存在')
    control=read_target(batch);write_target(batch,control.get('requested',jobs) if adaptive else jobs,jobs)
    for old in slots(batch)[jobs:]:
        if old['guardian_active']:(batch/'production-feed'/'slots'/f"{old['slot']}.retire").write_text('retire after current job',encoding='utf8')
    logs=batch/'production-feed'/'worker-logs';logs.mkdir(parents=True,exist_ok=True);result=[]
    for slot in slots(batch)[:jobs]:
        n=slot['slot']
        borrowed=batch/'production-feed'/'slots'/f'{n}.borrow'
        if borrowed.exists():
            try:until=float(borrowed.read_text(encoding='ascii'))
            except (OSError,ValueError):until=0
            if time.time()<until:
                result.append({'slot':n,'status':'temporarily_borrowed','until':until});continue
            borrowed.unlink(missing_ok=True)
        (batch/'production-feed'/'slots'/f'{n}.retire').unlink(missing_ok=True)
        if slot['guardian_active']:result.append({'slot':n,'status':'already_running','pid':slot['guardian_pid']});continue
        with (logs/f'slot-{n}.log').open('ab',buffering=0) as output:
            p=subprocess.Popen([str(python),'-u','-B','-X','utf8',str(worker),'--watch','--slot',str(n),'--interval',str(interval),'--from-position',str(from_position)],cwd=str(batch),stdin=subprocess.DEVNULL,stdout=output,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW|subprocess.DETACHED_PROCESS)
        result.append({'slot':n,'status':'started','pid':p.pid,'log':str(logs/f'slot-{n}.log')})
    # Duplicate scaler processes exit immediately on the shared OS lock.
    with (logs/'autoscaler.log').open('ab',buffering=0) as output:
        subprocess.Popen([sys.executable,'-u','-X','utf8','-m','cli_anything.wechat_public.production_scaler'],cwd=str(batch),stdin=subprocess.DEVNULL,stdout=output,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW|subprocess.DETACHED_PROCESS)
    click.echo(json.dumps({'workers':result,'mode':'local_only','autoscaler':'requested'},ensure_ascii=False))

@production.command('stop')
@click.pass_context
def stop(ctx):
    """Stop after each active project reaches a safe boundary."""
    batch=Path(ctx.obj['batch']);write_target(batch,0,0);active=[]
    for slot in slots(batch):
        if slot['guardian_active']:
            (batch/'production-feed'/'slots'/f"{slot['slot']}.retire").write_text('retire after current job',encoding='utf8');active.append(slot['slot'])
    click.echo(json.dumps({'status':'retire_requested','slots':active},ensure_ascii=False))
