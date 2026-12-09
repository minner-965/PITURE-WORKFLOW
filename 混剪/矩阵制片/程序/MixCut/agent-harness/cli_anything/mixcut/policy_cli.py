"""Publishing policy commands through the actual MixCut bridge."""
import click

def register(cli,invoke):
    @cli.group('policy')
    def policy():
        """Inspect and update automatic publishing rules."""
    @policy.command('show')
    @click.pass_context
    def show(ctx): invoke(ctx,'policy-show')
    @policy.command('set')
    @click.option('--daily-limit',type=click.IntRange(min=0),help='0 不限；不填保持原值。')
    @click.option('--gap',type=click.IntRange(min=0),help='分钟，0 不限。')
    @click.option('--douyin-gap-minutes',type=click.IntRange(min=0,max=10080),help='抖音同账号发布间隔，默认 60 分钟。')
    @click.option('--login-check-hours',type=click.IntRange(min=1,max=720),help='后台登录检查间隔，默认 24 小时。')
    @click.option('--windows',help='空字符串为全天。')
    @click.option('--accounts',type=click.IntRange(min=1),help='同视频每平台账号数。')
    @click.option('--ai-douyin/--no-ai-douyin',default=None)
    @click.option('--ai-xiaohongshu/--no-ai-xiaohongshu',default=None)
    @click.option('--ai-channels/--no-ai-channels',default=None)
    @click.pass_context
    def set_policy(ctx,**values): invoke(ctx,'policy-set',**{k:v for k,v in values.items() if v is not None})
    @policy.command('account')
    @click.argument('id')
    @click.option('--content-types',help='如 factory,article。')
    @click.option('--factory-ratio',type=click.IntRange(min=1))
    @click.option('--article-ratio',type=click.IntRange(min=1))
    @click.option('--daily-limit',type=click.IntRange(min=0),help='0 不限；不填保持原值。')
    @click.option('--gap',type=click.IntRange(min=0))
    @click.option('--windows')
    @click.option('--inherit-limit',is_flag=True,help='恢复继承全局每日上限。')
    @click.option('--inherit-gap',is_flag=True,help='恢复继承全局间隔。')
    @click.option('--inherit-windows',is_flag=True,help='恢复继承全局时段。')
    @click.pass_context
    def account(ctx,id,inherit_limit,inherit_gap,inherit_windows,**values):
        values={k:v for k,v in values.items() if v is not None}
        for flag,key in ((inherit_limit,'daily_limit'),(inherit_gap,'gap'),(inherit_windows,'windows')):
            if flag:
                if key in values: raise click.UsageError('不能同时设置覆盖值和继承同一项。')
                values[key]=None
        invoke(ctx,'account-policy',id=id,**values)
    @policy.command('accounts')
    @click.option('--id','ids',multiple=True,required=True)
    @click.option('--content-types',required=True)
    @click.pass_context
    def accounts(ctx,ids,content_types): invoke(ctx,'accounts-policy-bulk',ids=list(ids),content_types=content_types)


def register_retry(tasks,invoke):
    @tasks.command('retry-failed')
    @click.argument('id')
    @click.option('--sha',required=True)
    @click.option('--account',required=True)
    @click.option('--platform',required=True)
    @click.pass_context
    def retry_failed(ctx,id,sha,account,platform): invoke(ctx,'retry-failed',id=id,sha=sha,account=account,platform=platform)
