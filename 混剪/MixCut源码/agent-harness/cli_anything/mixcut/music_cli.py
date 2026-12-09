"""Music library commands on the same content studio bridge as the desktop."""
import click

def register(content, run):
    @content.group('music-library')
    def music_library():
        """Search, audition, approve or withdraw factory music."""
    @music_library.command('list')
    def show(): run({'action':'v2-music-list'})
    @music_library.command('search')
    @click.argument('keyword')
    def search(keyword): run({'action':'v2-music-search','keyword':keyword})
    @music_library.command('import')
    @click.argument('source')
    @click.option('--title',required=True)
    @click.option('--author',default='')
    @click.option('--source-url',required=True)
    def import_track(source,title,author,source_url): run({'action':'v2-music-import','source':source,'title':title,'author':author,'source_url':source_url})
    @music_library.command('approve')
    @click.argument('sha256')
    def approve(sha256): run({'action':'v2-music-approve','sha256':sha256})
    @music_library.command('withdraw')
    @click.argument('track')
    @click.option('--reason',required=True)
    def withdraw(track,reason): run({'action':'v2-music-withdraw','track':track,'reason':reason})
