"""Headless adapter for saved official WeChat exports and public articles."""
import json,shlex,sys,os
from datetime import date
from pathlib import Path
import click
from cli_anything.wechat_public.core import archive as lib
from cli_anything.wechat_public.utils.repl_skin import ReplSkin

def output(ctx,obj):
    click.echo(json.dumps(obj,ensure_ascii=False,indent=None if ctx.obj['json'] else 2))
@click.group(invoke_without_command=True)
@click.option('--json','as_json',is_flag=True,help='Output machine-readable JSON.')
@click.option('--batch',type=click.Path(path_type=Path),default=lib.DEFAULT_BATCH,show_default=True)
@click.option('--as-of',default=None,help='Reproducible user-local YYYY-MM-DD scope cutoff.')
@click.pass_context
def cli(ctx,as_json,batch,as_of):
    if as_of:
        try:date.fromisoformat(as_of)
        except ValueError as e:raise click.BadParameter('expected YYYY-MM-DD',param_hint='--as-of') from e
        os.environ['WECHAT_PUBLIC_AS_OF']=as_of
    ctx.ensure_object(dict);ctx.obj.update(json=as_json,batch=batch,as_of=as_of)
    if ctx.invoked_subcommand is None:ctx.invoke(repl)
@cli.group()
def archive():
    """Inspect local archived reader items without network access."""
@archive.command('show')
@click.option('--account',required=True,type=click.Choice(lib.ACCOUNTS))
@click.option('--source-id',required=True)
@click.pass_context
def show(ctx,account,source_id):
    """Validate an item URL, body path and SHA-256."""
    try:output(ctx,lib.show(ctx.obj['batch'],account,source_id))
    except lib.ArchiveError as e:raise click.ClickException(str(e)) from e
@archive.command('status')
@click.pass_context
def status(ctx):
    """Count locally verified bodies per account."""
    output(ctx,lib.status(ctx.obj['batch']))
@cli.group()
def article():
    """Read ordinary public official WeChat pages without login."""
@article.command('fetch')
@click.argument('url')
@click.option('--timeout',default=20.0,type=click.FloatRange(1,60),show_default=True)
@click.option('--account',type=click.Choice(lib.ACCOUNTS),help='Account identity for archive validation.')
@click.option('--title',help='Expected exact article title for archive validation.')
@click.option('--apply',is_flag=True,help='After this single successful fetch, archive without replacing files.')
@click.pass_context
def fetch(ctx,url,timeout,account,title,apply):
    """Fetch one public article; optionally validate and archive that same result."""
    if bool(account)!=bool(title) or (apply and not account):
        raise click.UsageError('--account and --title are both required for validation or --apply')
    try:
        from cli_anything.wechat_public.core.public_web import fetch_article
        data=fetch_article(url,timeout=timeout)
        if account:
            result=lib.import_public_data(ctx.obj['batch'],account,url,title,data,apply)
            result.update(mode='official_public_web',network_used=True,provenance='official_public_web')
            output(ctx,result)
        else:
            output(ctx,{**data,'network_used':True,'provenance':'official_public_web'})
    except ImportError as e:raise click.ClickException('public web backend is not installed yet') from e
    except Exception as e:raise click.ClickException(str(getattr(e,'code','error'))+': '+str(e)) from e
@archive.command('import-html')
@click.option('--account',required=True,type=click.Choice(lib.ACCOUNTS))
@click.option('--url',required=True,help='Official WeChat article URL, including identity parameters.')
@click.option('--title',required=True,help='Expected exact title.')
@click.option('--html-file',required=True,type=click.Path(exists=True,dir_okay=False,path_type=Path))
@click.option('--trusted-export',is_flag=True,required=True,help='Confirm this is an official HTML export obtained normally.')
@click.option('--apply',is_flag=True,help='Create new text and reader item after validation; default is dry run.')
@click.pass_context
def import_html(ctx,account,url,title,html_file,trusted_export,apply):
    """Validate an explicitly trusted local HTML export, then optionally import."""
    try:
        raw=html_file.read_bytes()
        if len(raw)>12_000_000:raise lib.ArchiveError('HTML exceeds 12 MB')
        output(ctx,lib.import_trusted_html(ctx.obj['batch'],account,url,title,raw,apply))
    except (OSError,lib.ArchiveError) as e:raise click.ClickException(str(e)) from e

@cli.command()
@click.pass_context
def repl(ctx):
    """Interactive command mode using the same one-shot commands."""
    skin=ReplSkin('wechat-public',version='0.1.0');skin.print_banner();session=skin.create_prompt_session() if sys.stdin.isatty() and sys.stdout.isatty() else None
    while True:
        try:line=skin.get_input(session) if session is not None else input()
        except (EOFError,KeyboardInterrupt):break
        if not line:continue
        if line.strip() in ('quit','exit'):break
        try:cli.main(args=(['--json'] if ctx.obj['json'] else [])+(['--as-of',ctx.obj['as_of']] if ctx.obj.get('as_of') else [])+['--batch',str(ctx.obj['batch'])]+shlex.split(line),standalone_mode=False)
        except (click.ClickException,click.Abort,ValueError) as e:skin.error(str(e))
    skin.print_goodbye()
from cli_anything.wechat_public.public_sources_cli import sources
from cli_anything.wechat_public.edition_batch_cli import collect
sources.add_command(collect)
cli.add_command(sources)

from cli_anything.wechat_public.corroboration_cli import corroborate
cli.add_command(corroborate)

from cli_anything.wechat_public.production_feed import feed_cli
cli.add_command(feed_cli)

from cli_anything.wechat_public.production_cli import production
cli.add_command(production)

def main():cli()
if __name__=='__main__':main()
