import click

def register(content,run):
    @content.group('publish-text')
    def publish_text():
        """Inspect or edit the publishing title, description and topics on a script."""
    @publish_text.command('show')
    @click.option('--ref','ref_id',required=True)
    def show(ref_id): run({'action':'list','id':ref_id})
    @publish_text.command('set')
    @click.option('--ref','ref_id',required=True)
    @click.option('--rev',required=True,type=int)
    @click.option('--variant',required=True)
    @click.option('--title',required=True)
    @click.option('--description',required=True)
    @click.option('--tag',multiple=True,required=True)
    def set_text(ref_id,rev,variant,title,description,tag):
        run({'action':'v2-publish-edit','ref_id':ref_id,'rev':rev,'variant_id':variant,
             'publish_text':{'title':title,'description':description,'hashtags':list(tag)}})
