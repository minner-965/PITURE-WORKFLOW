import click

def register(content,run):
    @content.command('sync-check')
    @click.option('--full',is_flag=True,help='额外读取并校验基础模型 SHA。')
    def sync_check(full): run({'action':'v2-check-sync','full':full})
