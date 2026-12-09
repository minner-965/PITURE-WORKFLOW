import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PUBLIC = ROOT.parents[1] / 'outputs' / '万物荟跨境口播三条'
LIB = Path(json.loads((ROOT / '制作规则.json').read_text('utf-8-sig'))['media_roots'][0]) / '素材库'


def zhenzhen_batch(code, rules):
    """Find the scripts, footage recipe and output folder for this episode."""
    base = rules['zhenzhen_production']
    batch = next(({**base, **series} for series in base.get('series', []) if code in series['episodes']), dict(base))
    import sys
    from contextlib import ExitStack
    sys.path.insert(0, 'F:/codex/矩阵制片/content')
    from store import configured_voices
    from render import Speech
    enabled = configured_voices()
    selected = rules['voice'].get('profile_name') or enabled[0]
    if selected not in enabled:
        raise ValueError('音色未在 MixCut 设置中启用')
    batch['voice'] = selected
    with ExitStack() as stack:
        current = Speech(stack).voice_identity(selected)
    rules['voice'].update(profile_name=selected, project_profile_id=current['voice_sha256'], engine=current['engine'], tempo=current['tempo'])
    rules['voice'].setdefault('additional_profiles', {})[selected] = dict(
        id=current['voice_sha256'], engine=current['engine'], tempo=current['tempo'])
    batch.update(engine=current['engine'], tempo=current['tempo'])
    return batch

# Each inner block is one continuous VoiceStudio performance. Vertical bars
# mark an editorially chosen line break for a 9:16 subtitle, never spoken.
FILMS = {
    '01': {
        'name': '第一款粉包，为什么先试一杯', 'seconds': 48,
        'blocks': [
            ['第一款粉包，|我为什么让你先冲一杯？', '你想给跨境店|做一款自己的粉包，', '说味道要淡一点。', '我先问两件事。'],
            ['第一，是入口太甜，', '还是喝完嘴里还甜？', '咱俩试同一杯，|你一说我就懂。'],
            ['第二，你的顾客|平时用什么杯子？', '同样一条粉，|小杯冲着刚好，', '换成办公室的大杯，', '味道可能就淡了。'],
            ['在万物荟，我会先挑一款|合适的成熟配方跟你试。', '喝完这一杯，我们再定，', '下一版该调甜味，', '还是该改每条装多少。'],
        ],
    },
    '02': {
        'name': '香港仓发货，产地怎么填', 'seconds': 47,
        'blocks': [
            ['明明从香港发货，|产地还得再问。', '你给跨境店上新，', '顾客问这瓶东西|在哪儿生产。'],
            ['快递面单摊开，', '上面写的是|香港仓库的地址。', '三句话就能问明白。', '谁发货？看面单。'],
            ['谁生产？', '问清厂名和生产地址。', '有什么能说明是港产？', '看这批货对应的产地文件。'],
            ['我们万物荟做香港生产、|发往内地的订单，', '会跟进香港产地来源证。', '拿到证，把货物描述|跟你订的那款对一遍，', '再给商品页填产地。'],
        ],
    },
    '03': {
        'name': '首单的钱，可能压在哪儿', 'seconds': 46,
        'blocks': [
            ['首单就得压几千瓶吗？', '先问工厂一句，|你说的起订量，', '指装好的成品，', '还是印着我品牌名的彩盒？'],
            ['比如你的跨境店|想先试三百瓶，', '一瓶配一个盒，', '这次只用得上三百个。'],
            ['要是彩盒得多印，', '可能货已经卖完了，', '钱还压在一摞空盒子上。'],
            ['在万物荟聊首单，|我会跟你分开核，', '成品最少做多少瓶，', '彩盒最少印多少个。'],
            ['多出来的盒子要花多少钱，', '下次补货还能不能用？', '两笔账算完，|再定第一批做多少。'],
        ],
    },
    '04': {
        'name': '没配方，第一款怎么做', 'seconds': 47,
        'blocks': [
            ['没有配方，能做自己的牌子吗？', '能。比如你开跨境店，', '想上一款软胶囊。'],
            ['来万物荟香港工厂，', '可以先看成熟配方的原料清单，', '再拿样品看看一粒有多大。'],
            ['你认可这一款，', '就接着定自己的品牌包装。'],
            ['如果你手里已经有样品，', '还想换掉一种原料，', '那就把样品和想改的地方', '一起给我们。'],
            ['先评估这个改动，', '再按确认的要求打样。'],
            ['只有选品方向，', '咱们就从选样聊起。', '有一处非改不可，', '就从那一处聊起。'],
        ],
    },
    '05': {
        'name': '六十粒胶囊，要用多大的瓶', 'seconds': 44,
        'blocks': [
            ['先数六十粒，再挑胶囊瓶。', '比如你给跨境店', '做一款硬胶囊，', '一瓶打算装六十粒。'],
            ['设计师看中一只瓶子，', '别家也是装六十粒。', '可胶囊换个大小，', '装进去就可能高出一截。'],
            ['在万物荟谈瓶装方案，', '我建议拿定好的胶囊样，', '照这个数实装。'],
            ['盖子合上会不会顶住？', '往手心倒两粒，', '瓶口顺不顺手？'],
            ['这两下试完，', '再把选中的瓶子交给设计师。', '标签该画多宽，', '量一下实物就有数了。'],
        ],
    },
    '06': {
        'name': '两家都说包到出货，怎么比', 'seconds': 49,
        'blocks': [
            ['两家都说“一站式”，', '让他们各填三行。', '第一行，打样。', '要改样，找谁？', '下一版由谁寄给你确认？'],
            ['第二行，包装。', '标签改过两次，', '谁确认最后的印稿？', '工厂拿哪一版去印？'],
            ['第三行，交货。', '万物荟做香港生产、', '发内地的订单，', '香港这边的出货资料我们跟进。'],
            ['交货地点也要写清，', '是交给你的货代，', '还是送到指定仓？'],
            ['两家填完，要是交货地点不同，', '中间那段谁安排、谁付钱？', '问清了再比总价。'],
        ],
    },
}

def plain(s):
    return s.replace('|', '')
