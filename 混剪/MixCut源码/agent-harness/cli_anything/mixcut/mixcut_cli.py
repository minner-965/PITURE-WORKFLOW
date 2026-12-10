import json, os, subprocess, sys
from pathlib import Path
import click
if hasattr(sys.stdout, "reconfigure"): sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"): sys.stderr.reconfigure(encoding="utf-8")

def configured_paths():
    path = Path(os.environ.get('MIXCUT_PATHS_FILE') or Path(os.environ.get('LOCALAPPDATA', Path.home()))/'MixCut/paths.json')
    return json.loads(path.read_text(encoding='utf-8-sig')) if path.is_file() else {}

def workspace_path():
    return Path(os.environ.get('MIXCUT_MATRIX_WORKSPACE') or configured_paths().get('workspace') or Path.home()/'MixCut/workspace')

def bridge_path():
    if override := os.environ.get('MIXCUT_CLI_BRIDGE'):
        return Path(override)
    installed = Path(os.environ.get('LOCALAPPDATA', Path.home()))/'Programs/MixCut/MixCut.CliBridge.exe'
    if installed.is_file():
        return installed
    return workspace_path()/'矩阵制片/程序/MixCut/cli-bridge-v20/MixCut.CliBridge.exe'

def content_tools():
    workspace = workspace_path()
    packaged = bridge_path().parent/'Resources/Brand'
    checkout = workspace/'矩阵制片/content'
    code = checkout if (checkout/'studio.py').is_file() else packaged
    python = os.environ.get('MIXCUT_CONTENT_PYTHON') or configured_paths().get('studio_python') or sys.executable
    return code, str(python)

def native_environment():
    env = os.environ.copy()
    sdk = workspace_path()/'WHFactory/project/work/sdk'
    if sdk.is_dir():
        env.setdefault('DOTNET_ROOT', str(sdk))
    env['PYTHONIOENCODING'] = 'utf-8'
    return env

def require_supervisor():
    root = Path(os.environ.get('MIXCUT_DATA_ROOT') or configured_paths().get('data_root') or Path(os.environ.get('APPDATA',Path.home()))/'MixCut')
    settings = root/'settings.json'
    if settings.is_file() and json.loads(settings.read_text(encoding='utf-8-sig')).get('workstation_mode') == 'colleague':
        raise click.ClickException('同事模式请从已通过的飞书文案队列制作本机成片。')

def invoke(ctx, action, **values):
    payload = {'action': action, **values}
    if ctx.obj.get('database'): payload['database'] = ctx.obj['database']
    env = native_environment()
    if action == 'project-export' and ctx.obj.get('database'): env['MIXCUT_DATA_ROOT'] = str(Path(ctx.obj['database']).resolve().parent)
    proc = subprocess.run([str(bridge_path())], input=json.dumps(payload, ensure_ascii=False), text=True, encoding='utf-8', capture_output=True, env=env)
    try: out = json.loads(proc.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError): raise click.ClickException('Bridge failed: ' + proc.stderr.strip())
    if not out.get('ok'): raise click.ClickException(out.get('error', 'Bridge failed'))
    click.echo(json.dumps(out['result'], ensure_ascii=False, indent=2))

@click.group()
@click.option('--database', type=click.Path(), help='Publishing database; defaults to MixCut configured database.')
@click.option('--json', '--json-output', 'json_output', is_flag=True, help='Output is JSON by default.')
@click.pass_context
def cli(ctx, database, json_output):
    """Use MixCut publishing services. No command uploads directly."""
    ctx.ensure_object(dict); ctx.obj['database'] = database

@cli.command('migrate')
@click.pass_context
def migrate(ctx): invoke(ctx, 'migrate')

@cli.command('account-audit')
@click.argument('id')
@click.pass_context
def account_audit(ctx,id): invoke(ctx,'account-audit',id=id)

@cli.command('account-check')
@click.argument('id')
@click.pass_context
def account_check(ctx,id): invoke(ctx,'account-check',id=id)

@cli.command('account-find-title')
@click.argument('id')
@click.option('--task',required=True)
@click.option('--sha',required=True)
@click.option('--post-id', default='', help='已经核实的作品编号，按原始文本比对。')
@click.option('--reconcile', is_flag=True, help='用平台回执补录已发布状态，不上传。')
@click.pass_context
def account_find_title(ctx,id,task,sha,post_id,reconcile):
    """Read the platform receipt for this task in its bound account."""
    invoke(ctx,'account-find-title',id=id,task=task,sha=sha.lower(),post_id=post_id,reconcile=reconcile)

@cli.command('creative-controls-test')
@click.option('--input', required=True, type=click.Path(exists=True,dir_okay=False))
@click.pass_context
def creative_controls_test(ctx, input): invoke(ctx, 'creative-controls-test', input=str(Path(input).resolve()))

@cli.group()
def project(): pass
@project.command('create-acceptance')
@click.option('--request',required=True,type=click.Path(exists=True,dir_okay=False))
@click.pass_context
def project_create_acceptance(ctx,request): invoke(ctx,'project-create-acceptance',request=str(Path(request).resolve()))
@project.command('export')
@click.argument('id')
@click.option('--mode',type=click.Choice(['normal','dub']),default='normal')
@click.option('--output',required=True,type=click.Path(dir_okay=False))
@click.option('--bgm',type=click.Path(exists=True,dir_okay=False))
@click.option('--volume',type=float,default=0.6)
@click.option('--compat-test',is_flag=True)
@click.option('--compat-music',type=click.Path(exists=True,dir_okay=False))
@click.pass_context
def project_export(ctx,id,mode,output,bgm,volume,compat_test,compat_music): invoke(ctx,'project-export',id=id,mode=mode,output=str(Path(output).resolve()),bgm=bgm,volume=volume,compat=compat_test,compat_music=compat_music)
@project.command('schemes')
@click.pass_context
def project_schemes(ctx): invoke(ctx,'project-schemes')
@project.command('timeline')
@click.argument('id')
@click.option('--mode',type=click.Choice(['normal','dub']),default='normal')
@click.pass_context
def project_timeline(ctx,id,mode): invoke(ctx,'project-timeline',id=id,mode=mode)

@cli.group()
def tasks(): pass
@tasks.command('list')
@click.pass_context
def task_list(ctx): invoke(ctx, 'list')
@tasks.command('inspect')
@click.argument('id')
@click.pass_context
def inspect(ctx, id):
    """查看任务的作品链接、需补声明或话题，以及表单截图。"""
    invoke(ctx, 'inspect', id=id)

@cli.group()
def inbox(): pass
@inbox.command('configure')
@click.argument('path', type=click.Path(exists=True, file_okay=False))
@click.option('--account', required=True)
@click.option('--platform', required=True)
@click.option('--test/--no-test', default=False)
@click.pass_context
def configure(ctx, path, account, platform, test): invoke(ctx, 'inbox-configure', path=str(Path(path).resolve()), account=account, platform=platform, test=test)
@inbox.command('record-origins')
@click.option('--id', 'ids', multiple=True, required=True)
@click.pass_context
def record_origins(ctx, ids): invoke(ctx, 'inbox-record-origins', ids=ids)
@inbox.command('status')
@click.pass_context
def status(ctx): invoke(ctx, 'inbox-status')
@inbox.command('scan')
@click.pass_context
def scan(ctx): invoke(ctx, 'inbox-scan')
@inbox.command('baseline')
@click.argument('manifest', type=click.Path(exists=True, dir_okay=False))
@click.option('--retire-extra-tests', is_flag=True, help='Also suppress exact copies of existing test-inbox drafts.')
@click.pass_context
def baseline(ctx, manifest, retire_extra_tests):
    """Exclude the listed old file paths from unattended intake."""
    invoke(ctx, 'inbox-baseline', manifest=str(Path(manifest).resolve()), retire_extra_tests=retire_extra_tests)

@inbox.command('scan-matrix')
@click.option('--rounds', type=click.IntRange(1, 100), default=1)
@click.pass_context
def scan_matrix(ctx, rounds):
    """Scan the configured content inboxes and report native queue status."""
    invoke(ctx, 'inbox-matrix-scan', rounds=rounds)

@inbox.command('automation')
@click.option('--enabled', type=click.Choice(['on', 'off']))
@click.option('--platform', 'platforms', multiple=True)
@click.pass_context
def inbox_automation(ctx, enabled, platforms):
    """Read or set automatic publishing and registered intake platforms."""
    values = {}
    if enabled is not None:
        values['enabled'] = enabled == 'on'
    if platforms:
        values['platforms'] = platforms
    invoke(ctx, 'matrix-automation', **values)
@inbox.command('watch')
@click.pass_context
def watch(ctx):
    """Poll the configured MixCut inbox service until interrupted."""
    invoke(ctx, 'inbox-watch')
@tasks.command('prepare-only')
@click.argument('task')
@click.option('--account', required=True, help='本机账号 ID。')
@click.option('--sha', required=True, help='成片 SHA256。')
@click.pass_context
def prepare_only(ctx, task, account, sha):
    """核验身份并准备发布表单，不提交；自动发布必须关闭。"""
    invoke(ctx, 'queue-prepare-only', task=task, account=account, sha=sha)

@tasks.command('progress')
@click.argument('task')
@click.pass_context
def task_progress(ctx, task):
    """读取后台最近进度和距上次事件的秒数。"""
    invoke(ctx, 'queue-progress', task=task)

@cli.command('account-unpause')
@click.argument('id')
@click.pass_context
def account_unpause(ctx, id):
    """恢复账号并清零连续异常计数。"""
    invoke(ctx, 'account-unpause', id=id)

@cli.command('preview')
@click.option('--id', 'ids', multiple=True, required=True)
@click.option('--first', required=True)
@click.option('--last', required=True)
@click.option('--windows', default='09:00-18:00')
@click.option('--gap', default=60, type=int)
@click.pass_context
def preview(ctx, ids, first, last, windows, gap): invoke(ctx, 'preview', ids=ids, first=first, last=last, windows=windows, gap=gap)

@cli.command('plan')
@click.option('--id', 'ids', multiple=True, required=True)
@click.option('--first', required=True)
@click.option('--last', required=True)
@click.option('--windows', required=True)
@click.option('--gap', required=True, type=int)
@click.pass_context
def plan(ctx, ids, first, last, windows, gap): invoke(ctx, 'plan', ids=ids, first=first, last=last, windows=windows, gap=gap)

@tasks.command('import')
@click.argument('path', type=click.Path(exists=True))
@click.option('--platform', required=True)
@click.option('--batch', default='')
@click.option('--title', default='{标题}')
@click.option('--description', default='')
@click.option('--tags', default='')
@click.option('--test/--no-test', default=False)
@click.pass_context
def import_tasks(ctx, path, platform, batch, title, description, tags, test):
    invoke(ctx, 'import', path=str(Path(path).resolve()), platform=platform, batch=batch, title=title, description=description, tags=tags, test=test)
@tasks.command('run-next')
@click.pass_context
def run_next(ctx):
    """Run one due task using MixCut's native publishing queue."""
    invoke(ctx, 'queue-run-next')
@tasks.command('withdraw')
@click.argument('ids', nargs=-1, required=True, type=click.UUID)
@click.pass_context
def withdraw_tasks(ctx, ids):
    """Withdraw selected unpublished revisions through the desktop queue."""
    invoke(ctx, 'withdraw-tasks', ids=[str(value) for value in ids])


@tasks.command('delete-drafts')
@click.option('--id-sha', multiple=True, required=True, help='GUID=SHA256; all drafts are deleted in one transaction.')
@click.pass_context
def delete_drafts(ctx, id_sha):
    pairs=[]
    for value in id_sha:
        parts=value.split('=',1)
        if len(parts)!=2 or len(parts[1])!=64: raise click.BadParameter('Expected GUID=SHA256')
        pairs.append({'id':parts[0],'sha256':parts[1]})
    invoke(ctx,'delete-drafts',items=pairs)
@tasks.command('edit-schedule')
@click.argument('id')
@click.option('--sha', required=True)
@click.option('--account', required=True)
@click.option('--platform', required=True)
@click.option('--at', required=True)
@click.option('--test/--no-test', default=False)
@click.option('--public/--no-public', default=False)
@click.option('--direct/--no-direct', default=False)
@click.option('--description', default=None)
@click.option('--tags', default=None)
@click.pass_context
def edit_schedule(ctx, id, sha, account, platform, at, test, public, direct, description, tags):
    values=dict(id=id, sha=sha, account=account, platform=platform, at=at, test=test, public=public, direct=direct)
    if description is not None: values['description']=description
    if tags is not None: values['tags']=tags
    invoke(ctx, 'schedule', **values)
@tasks.command('confirm')
@click.argument('id')
@click.option('--sha', required=True)
@click.option('--account', required=True)
@click.option('--platform', required=True)
@click.pass_context
def confirm(ctx, id, sha, account, platform): invoke(ctx, 'confirm', id=id, sha=sha, account=account, platform=platform)

@cli.group()
def factory(): pass

@factory.command('verification')
@click.option('--open', 'platform', type=click.Choice(['抖音', '小红书']))
def factory_verification(platform):
    """Show pending material-search verification or open its official window."""
    if platform:
        run_studio({'action': 'v2-material-verify', 'platform': platform})
    else:
        run_studio({'action': 'v2-material-alerts'})

@factory.command('split-shots')
@click.option('--destination', required=True, type=click.Path(exists=True, file_okay=False))
@click.option('--group', required=True)
@click.option('--ref', 'ref_id', required=True)
@click.option('--recover-existing', is_flag=True, help='仅恢复已有镜头的元数据和联系表，不重新编码。')
def factory_split_shots(destination, group, ref_id, recover_existing):
    require_supervisor()
    code, python = content_tools()
    script = code/'content_prototypes/split_shots.py'
    if not script.is_file():
        script = workspace_path()/'WHFactory/project/work/mixcut-windows-main/tools/content-prototypes/split_shots.py'
    command=[python,'-X','utf8',str(script),str(Path(destination).resolve()),group,ref_id]
    if recover_existing: command.append('--recover-existing')
    result=subprocess.run(command,env={**os.environ,'PYTHONIOENCODING':'utf-8'})
    if result.returncode: raise click.exceptions.Exit(result.returncode)
@factory.command('replenish')
@click.option('--keyword', 'keywords', multiple=True, help='搜索食品工厂或跨境保健食品，匹配公开工厂来源后自动拆镜核验。')
@click.option('--link', 'links', multiple=True, help='可多次传入抖音作品或分享链接。')
@click.option('--keyword-document', is_flag=True, help='每次新任务读取桌面的素材搜索关键词.txt。')
@click.option('--job', 'job_id', help='批次编号，可用于继续已有任务。')
@click.option('--exclude-id', 'exclude_ids', multiple=True, help='本轮已尝试的作品ID，防止重复下载。')
@click.option('--review-file', type=click.Path(exists=True,dir_okay=False), help='登记已逐镜复核的来源清单。')
@click.option('--smoke', is_flag=True, help='试跑：10 个固定镜头并行走完画面判断、去字和复查，至少 8 个通过才能开批次。')
def factory_replenish(keywords, links, keyword_document, job_id, exclude_ids, review_file, smoke):
    """Search/download/vet food footage, or register a reviewed shot manifest."""
    require_supervisor()
    if smoke:
        run_studio({'action':'v2-material-smoke'})
        return
    if not review_file and not exclude_ids:
        if not (keywords or links or keyword_document or job_id): raise click.UsageError('请提供关键词、抖音链接或关键词文档')
        request={'action':'v2-material-batch','keywords':keywords,'links':links,
                 'keyword_document':keyword_document,'job_id':job_id}
        run_studio(request)
        return
    code, _ = content_tools()
    sys.path.insert(0,str(code))
    from factory_replenish import replenish, register_reviewed
    if review_file and keywords: raise click.UsageError('--review-file 与 --keyword 不可同时使用')
    if not review_file and not keywords: raise click.UsageError('请提供 --keyword 或 --review-file')
    import contextlib
    with contextlib.redirect_stdout(sys.stderr):
        if review_file:
            review=json.loads(Path(review_file).read_text(encoding='utf-8-sig'))
            if 'owned_reviewed_scenes' in review:
                from factory_owned_replenish import register_owned
                result=register_owned(review_file)
            else:
                result=register_reviewed(review_file)
        else:
            result=replenish(list(keywords),exclude_source_ids=exclude_ids)
    click.echo(json.dumps(result,ensure_ascii=False,indent=2))

@factory.command('refresh-assets')
def factory_refresh_assets():
    run_studio({'action':'v2-material-refresh'})

@factory.command('render')
@click.option('--request', required=True, type=click.Path(exists=True,dir_okay=False))
def factory_render(request):
    """Render a factory request via the original portable entrypoint."""
    require_supervisor()
    root=workspace_path()/'WHFactory'
    command=[str(root/'runtime/python/python.exe'),'-B','-u','-X','utf8',str(root/'project/work/migration_factory/runtime/run.py'),'--python',str(root/'project/work/wanwuhui_1125/mixcut_adapter.py'),'--request',str(Path(request).resolve())]
    env=os.environ.copy();env['PYTHONIOENCODING']='utf-8'
    proc=subprocess.Popen(command,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf8',errors='replace',env=env)
    import threading
    def err():
        for line in proc.stderr: click.echo(line,err=True,nl=False)
    threading.Thread(target=err,daemon=True).start()
    for line in proc.stdout: click.echo(line,nl=False)
    if proc.wait(): raise click.exceptions.Exit(proc.returncode)

@factory.command('handoff-single')
@click.option('--file', 'film', required=True, type=click.Path(exists=True,dir_okay=False))
@click.option('--manifest', required=True, type=click.Path(exists=True,dir_okay=False))
@click.option('--sha', required=True)
@click.option('--key', required=True)
@click.option('--name', required=True)
@click.option('--outbox', required=True, type=click.Path(exists=True,file_okay=False))
def factory_handoff_single(film,manifest,sha,key,name,outbox):
    """Use the normal factory single-film delivery ledger and atomic handoff."""
    require_supervisor()
    if len(sha)!=64 or any(c not in '0123456789abcdefABCDEF' for c in sha): raise click.BadParameter('Full SHA-256 required')
    code, python = content_tools()
    env=native_environment();env.setdefault('MIXCUT_CONTENT_BIN',str(bridge_path().parent/'bin'))
    command=[python,str(code.parent/'delivery.py'),'factory-single','--file',str(Path(film).resolve()),'--manifest',str(Path(manifest).resolve()),'--sha256',sha.lower(),'--key',key,'--name',name,'--outbox',str(Path(outbox).resolve())]
    result=subprocess.run(command,text=True,encoding='utf8',errors='replace',capture_output=True,env=env)
    if result.stdout: click.echo(result.stdout,nl=False)
    if result.stderr: click.echo(result.stderr,err=True,nl=False)
    if result.returncode: raise click.exceptions.Exit(result.returncode)

def run_studio(request):
    env = native_environment()
    action = str(request.get('action') or '')
    if action.startswith('v2-feishu-') or action == 'v2-pipeline-step':
        if 'app_secret' in request:
            raise click.ClickException('请从 MixCut 设置保存飞书密钥')
        mode = '--script-pipeline' if action == 'v2-pipeline-step' else '--feishu-review'
        command = [str(bridge_path()), mode]
        proc = subprocess.run(command,input=json.dumps(request,ensure_ascii=False),text=True,
                              encoding='utf8',errors='replace',capture_output=True,env=env)
        try:
            result = json.loads(proc.stdout)
        except ValueError:
            raise click.ClickException('飞书审稿服务返回格式无效') from None
        if proc.returncode or 'error' in result:
            raise click.ClickException(result.get('error') or '飞书审稿操作未完成')
        click.echo(json.dumps(result,ensure_ascii=False))
        return
    code, python = content_tools()
    env.setdefault('MIXCUT_CONTENT_NATIVE_DB', str(Path(os.environ.get('MIXCUT_DATA_ROOT') or configured_paths().get('data_root') or Path(os.environ.get('APPDATA', Path.home()))/'MixCut')/'mixcut.db'))
    command=[python, '-B', '-X', 'utf8', str(code/'studio.py')]
    proc=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf8',errors='replace',env=env)
    import threading
    def errors():
        for line in proc.stderr: click.echo(line,err=True,nl=False)
    threading.Thread(target=errors,daemon=True).start()
    proc.stdin.write(json.dumps(request,ensure_ascii=False)+'\n');proc.stdin.close()
    last=None
    for line in proc.stdout:
        click.echo(line,nl=False)
        try: last=json.loads(line)
        except ValueError: pass
    code=proc.wait()
    if code or not isinstance(last,dict) or 'error' in last: raise click.exceptions.Exit(code or 1)

@cli.command('reference-purpose')
@click.option('--ref', 'ref_id', required=True)
@click.option('--rev', type=int, required=True)
@click.option('--sha', required=True)
@click.option('--purpose', type=click.Choice(['补镜','对标及补镜','真实对标']), required=True)
@click.option('--evidence', required=True)
def reference_purpose(ref_id, rev, sha, purpose, evidence):
    run_studio({'action':'reference-purpose','id':ref_id,'rev':rev,'sha256':sha,'purpose':purpose,'evidence':evidence})

@cli.command('reference-scope')
@click.option('--ref', 'ref_id', required=True)
@click.option('--rev', type=int, required=True)
@click.option('--sha', required=True)
@click.option('--scope', type=click.Choice(['异业','食品用途待核','包装类','AI生成','待逐镜核验','非四剂型']), required=True)
@click.option('--reason', required=True)
@click.option('--evidence-file', type=click.Path(exists=True,dir_okay=False))
def reference_scope(ref_id, rev, sha, scope, reason, evidence_file):
    request={'action':'reference-scope','id':ref_id,'rev':rev,'sha256':sha,'scope':scope,'reason':reason}
    if evidence_file: request['evidence_file']=str(Path(evidence_file).resolve())
    run_studio(request)

@cli.command('creative-withdraw')
@click.option('--ref', 'ref_id', required=True)
@click.option('--rev', type=int, required=True)
@click.option('--kind', type=click.Choice(['variant','curated']), required=True)
@click.option('--draft-id', required=True)
@click.option('--sha', required=True)
@click.option('--reason', required=True)
def creative_withdraw(ref_id, rev, kind, draft_id, sha, reason):
    run_studio({'action':'creative-withdraw','id':ref_id,'rev':rev,'kind':kind,'draft_id':draft_id,'sha256':sha,'reason':reason})

@cli.group()
def content():
    """Work with the MixCut content studio."""

@content.command('list')
@click.option('--ref', 'ref_id')
@click.option('--source', help='来源，例如 同事 或 MixCut')
@click.option('--submitter', help='提交人姓名或 Open ID（可输入一部分）')
def content_list(ref_id, source, submitter):
    run_studio({'action': 'list', **({'id': ref_id} if ref_id else {}), **({'source': source} if source else {}), **({'submitter': submitter} if submitter else {})})

@content.command('submit')
@click.option('--title', required=True, help='工厂口播标题')
@click.option('--file', 'body_file', required=True, type=click.File('r', encoding='utf-8-sig'), help='UTF-8 正文文件')
def content_submit(title, body_file):
    """Check and submit a factory script to Feishu in colleague mode."""
    body = body_file.read().strip()
    if not title.strip() or not body:
        raise click.UsageError('请填写标题和正文。')
    run_studio({'action': 'v2-feishu-submit', 'title': title.strip(), 'body': body})

@content.command('feishu-test')
def content_feishu_test():
    """Read the Feishu table header and one row using credentials saved in MixCut."""
    run_studio({'action': 'v2-feishu-test'})

@content.group('reflib')
def content_reflib():
    """参考文案库：下载视频原地提取口播文字，写新稿时挑参考仿写。"""

@content_reflib.command('scan')
def content_reflib_scan():
    """登记两处下载目录里的新视频，并并入对标视频文字。"""
    run_studio({'action': 'v2-reflib-scan'})

@content_reflib.command('status')
def content_reflib_status():
    run_studio({'action': 'v2-reflib-status'})

@content_reflib.command('start')
def content_reflib_start():
    """后台低优先级转写和打标签，可断点续跑。"""
    run_studio({'action': 'v2-reflib-start'})

@content_reflib.command('transcribe')
@click.option('--limit', type=int)
def content_reflib_transcribe(limit):
    run_studio({'action': 'v2-reflib-transcribe', **({'limit': limit} if limit else {})})

@content_reflib.command('tag')
@click.option('--limit', type=int)
def content_reflib_tag(limit):
    run_studio({'action': 'v2-reflib-tag', **({'limit': limit} if limit else {})})

@content_reflib.command('pick')
@click.option('--stage', required=True, type=click.Choice(['label','ingredient','content','certificate','bonded','ecommerce']))
@click.option('--question', default='')
@click.option('--count', type=click.IntRange(1,10), default=3, show_default=True)
def content_reflib_pick(stage, question, count):
    run_studio({'action': 'v2-reflib-pick', 'stage': stage, 'question': question, 'count': count})

@content_reflib.command('write')
@click.option('--stage', required=True, type=click.Choice(['label','ingredient','content','certificate','bonded','ecommerce']))
@click.option('--count', type=click.IntRange(1,5), default=1, show_default=True)
@click.option('--question', default='', help='想回答的老板问题，用来挑参考')
@click.option('--send-feishu', is_flag=True, help='写好后送飞书审核；不加只存本地待审批')
def content_reflib_write(stage, count, question, send_feishu):
    """从参考文案库挑参考，用现行文案 skill 仿写，并和所有旧稿查重。"""
    require_supervisor()
    run_studio({'action': 'v2-reflib-write', 'stage': stage, 'count': count, 'question': question, 'send_feishu': send_feishu})

@content.command('import')
@click.argument('paths', nargs=-1, required=True, type=click.Path(exists=True))
def content_import(paths):
    run_studio({'action': 'import', 'paths': [str(Path(p).resolve()) for p in paths]})

@content.command('voice-preview')
@click.argument('voice')
def content_voice_preview(voice):
    """Synthesize a short sample with a registered production voice."""
    run_studio({'action': 'v2-voice-preview', 'voice': voice})

@content.command('music')
@click.argument('mode', type=click.Choice(['on', 'off']))
def content_music(mode):
    """Set background music for factory films made from this point on."""
    run_studio({'action': 'v2-production-music', 'enabled': mode == 'on'})

@content.command('sound-effects')
@click.argument('mode', required=False, default='status', type=click.Choice(['status', 'on', 'off']))
def content_sound_effects(mode):
    """Read or change the shared factory-film sound effects setting."""
    request = {'action': 'v2-production-effects'}
    if mode != 'status':
        request['enabled'] = mode == 'on'
    run_studio(request)

@content.command('stage')
@click.option('--ref', 'ref_id', required=True)
@click.option('--rev', type=int, required=True)
@click.option('--stage', required=True, type=click.Choice(['label','ingredient','content','certificate','bonded','ecommerce','none']))
def content_stage(ref_id, rev, stage):
    run_studio({'action':'v2-stage', 'ref_id':ref_id, 'rev':rev, 'stage':stage})

@content.command('generate')
@click.option('--ref', 'ref_id', required=True)
@click.option('--rev', type=int, required=True)
@click.option('--count', type=click.IntRange(1,5), default=3, show_default=True)
@click.option('--source-file', type=click.Path(exists=True, dir_okay=False))
def content_generate(ref_id, rev, count, source_file):
    request={'action':'v2-generate','ref_id':ref_id,'rev':rev,'count':count,'replace':True}
    if source_file: request['source_text']=Path(source_file).read_text(encoding='utf-8-sig')
    run_studio(request)

@content.command('review')
@click.option('--ref', 'ref_id', required=True)
@click.option('--rev', type=int, required=True)
@click.option('--variant', 'variant_id', required=True)
@click.option('--decision', type=click.Choice(['approve','reject']), required=True)
def content_review(ref_id, rev, variant_id, decision):
    run_studio({'action':'v2-'+decision,'ref_id':ref_id,'rev':rev,'variant_id':variant_id})

@content.command('rewrite')
@click.option('--ref', 'ref_id', required=True)
@click.option('--rev', type=int, required=True)
@click.option('--variant', 'variant_id', required=True)
def content_rewrite(ref_id, rev, variant_id):
    run_studio({'action':'v2-rewrite','ref_id':ref_id,'rev':rev,'variant_id':variant_id})

@content.command('export-scripts')
@click.option('--ref', 'ref_ids', multiple=True, required=True)
@click.option('--output', type=click.Path(dir_okay=False))
def content_export(ref_ids, output):
    request={'action':'v2-export-scripts','ref_ids':list(ref_ids)}
    if output: request['output_path']=str(Path(output).resolve())
    run_studio(request)

@content.command('request')
@click.argument('request_file', type=click.Path(exists=True,dir_okay=False))
def content_request(request_file):
    """Pass a JSON request to the normal content studio backend."""
    request=json.loads(Path(request_file).read_text(encoding='utf-8-sig'))
    if not isinstance(request,dict) or not (str(request.get('action','')).startswith('v2-') or request.get('action') == 'extract'):
        raise click.BadParameter('Expected an object with a v2- or extract action')
    run_studio(request)

@content.group('batch')
def content_batch():
    """Manage batches of approved complete scripts."""

@content_batch.command('list')
def content_batch_list():
    run_studio({'action':'v2-batch-list'})

@content_batch.command('create')
@click.option('--name', default='')
@click.option('--item', 'items', multiple=True, required=True, help='REF_ID=VARIANT_ID; repeat for each approved script.')
def content_batch_create(name, items):
    rows=[]
    for item in items:
        parts=item.split('=',1)
        if len(parts)!=2 or not all(parts): raise click.BadParameter('Expected REF_ID=VARIANT_ID')
        rows.append({'ref_id':parts[0],'variant_id':parts[1]})
    run_studio({'action':'v2-batch-create','name':name,'items':rows})

@content_batch.command('render')
@click.argument('batch_id')
def content_batch_render(batch_id):
    run_studio({'action':'v2-batch-render','batch_id':batch_id})

@content_batch.command('handoff')
@click.argument('batch_id')
def content_batch_handoff(batch_id):
    run_studio({'action':'v2-batch-handoff','batch_id':batch_id})

@content.group('pipeline')
def content_pipeline():
    """Inspect and control automatic approved-script production."""

@content_pipeline.command('status')
def pipeline_status():
    run_studio({'action':'v2-pipeline-status'})

@content_pipeline.command('toggle')
@click.argument('state', type=click.Choice(['on','off']))
def pipeline_toggle(state):
    run_studio({'action':'v2-pipeline-toggle','enabled':state=='on'})

@content_pipeline.command('enqueue')
@click.option('--ref', 'ref_id', required=True)
@click.option('--variant', 'variant_id', required=True)
@click.option('--approval', 'approval_id', required=True)
def pipeline_enqueue(ref_id, variant_id, approval_id):
    run_studio({'action':'v2-pipeline-enqueue','ref_id':ref_id,'variant_id':variant_id,'approval_id':approval_id})

@content_pipeline.command('step')
@click.option('--review-task', help='仅制作指定队列任务，质检后停在本地看片。')
@click.option('--task-id', help='手动制作一篇已通过稿件。')
def pipeline_step(review_task, task_id):
    if task_id and review_task:
        raise click.UsageError('请选择 --task-id 或 --review-task。')
    request = {'action':'v2-pipeline-step'}
    if review_task:
        request['review_task_id'] = review_task
    if task_id:
        request['approved_task_id'] = task_id
    run_studio(request)

@content_pipeline.command('action')
@click.argument('task_id')
@click.argument('operation', type=click.Choice(['retry','cancel']))
def pipeline_action(task_id, operation):
    run_studio({'action':'v2-pipeline-action','task_id':task_id,'operation':operation})

from cli_anything.mixcut.music_cli import register as register_music
register_music(content, run_studio)
from cli_anything.mixcut.publish_cli import register as register_publish_text
register_publish_text(content, run_studio)
from cli_anything.mixcut.policy_cli import register as register_policy
register_policy(cli, invoke)
from cli_anything.mixcut.policy_cli import register_retry
register_retry(tasks, invoke)
from cli_anything.mixcut.sync_cli import register as register_sync
register_sync(content, run_studio)













@cli.group("setup")
def setup():
    """Inspect and configure portable content paths."""

@setup.command("list")
def setup_list():
    run_studio({"action":"v2-settings-list"})

@setup.command("check")
def setup_check():
    run_studio({"action":"v2-settings-check"})

@setup.command("set")
@click.argument("key")
@click.argument("value", type=click.Path())
def setup_set(key, value):
    run_studio({"action":"v2-settings-set", "key":key, "value":value})

if __name__ == '__main__': cli()
