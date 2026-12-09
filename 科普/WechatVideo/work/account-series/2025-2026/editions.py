"""Choose and checkpoint an editorial treatment while holding the single render slot."""
import json

from material import produced, read, scope, series_rules
import narrative

profiles={
    '机场机械翻牌':('dispatch-board','#fff5dd','#19222a','#ffd06a','dashboard-pulse'),
    '植物图谱':('botanical-plate','#f6efdc','#183c32','#983951','field-guitar'),
    '俯拍装箱演示':('packing-bench','#e9dff0','#302138','#ff8245','board-mallet'),
    '开盒比价':('pack-compare','#f6ecda','#1c3231','#c2462e','isometric-plucks'),
    '市场观察快报':('market-brief','#edf5ed','#142b37','#aaf464','dashboard-pulse'),
    '产品杂志短片':('brand-portrait','#f2e4cc','#241e26','#da8348','magazine-keys'),
    '品牌侧写短片':('brand-portrait','#f2e4cc','#241e26','#da8348','magazine-keys'),
    '双包裹情景推演':('parcel-story','#ffe9c1','#122e36','#f77549','isometric-plucks'),
    '工厂实拍对照':('factory-film','#f6f3e9','#173f38','#b65031','field-guitar'),
    '纪实手记':('field','#f3ecdc','#29322e','#965032','field-guitar'),
    '动态白板':('board','#f6faf2','#173e42','#176d68','board-mallet'),
    '深蓝金图解':('gold','#fff4df','#0b1928','#efbc61','gold-keys'),
    '数据看板':('dashboard','#eff8f6','#122d39','#247684','dashboard-pulse'),
    '杂志图解':('magazine','#f8eedf','#312f39','#993b44','magazine-keys'),
    '档案对读':('archive-table','#f5f4eb','#183139','#a44234','archive-keys'),
    '等距作业图':('isometric','#edf1df','#17352f','#bd5134','isometric-plucks'),
    '瑞士动态排版':('swiss','#f7f4ec','#1e2226','#b9362c','dashboard-pulse'),
    '工程蓝图':('blueprint','#eaf7fa','#15364c','#80d0d5','draft-keys'),
    '纸片拼贴':('collage','#f8e8c9','#342e40','#ac4739','field-guitar'),
    '线路分站图':('stations','#edf2eb','#193c41','#007c75','isometric-plucks'),
    '动态问答':('kinetic','#fff3d6','#282540','#eeb86c','magazine-keys'),
    '报刊双栏':('newsprint','#f5efe0','#282822','#983f32','archive-keys'),
    '票据拆账':('receipt-roll','#f6f1dc','#244437','#a14b2e','board-mallet'),
}

def assign_edition(ep):
    """Previously accepted episodes retain their own edition receipt."""
    import sys
    sys.path.insert(0,str(scope.parents[2]/'_kit'))
    from science_workflow import choose_and_reserve, normalize, visual_project
    from science_history import POLICY
    direction = choose_and_reserve(ep,normalize(ep))
    shots = [{k: shot[k] for k in ('id','engine','source')} for shot in visual_project(ep)['shots']]
    return dict(name=direction.get('name',direction['id']), selection=POLICY,
                engine=list(dict.fromkeys(shot['engine'] for shot in shots)), shots=shots,
                reason=direction['reason'], reference=direction['reference'], axes=direction['axes'])


def transition(kind,scene,start):
    if not scene:
        return ''
    path=f'#shot{scene} .scene-change'
    if kind=='field':
        return f'tl.fromTo("{path}",{{scaleY:1}},{{scaleY:0,duration:.23,ease:"power2.out"}},{start:.4f});'
    if kind=='board':
        return f'tl.fromTo("{path}",{{scaleX:.02,opacity:.92}},{{scaleX:1,opacity:0,duration:.40,ease:"sine.out"}},{start:.4f});'
    if kind=='gold':
        return f'tl.fromTo("{path}",{{scaleX:.08,opacity:.85}},{{scaleX:1,opacity:0,duration:.34,ease:"power2.out"}},{start:.4f});'
    if kind=='dashboard':
        return f'tl.fromTo("{path}",{{y:0,opacity:.85}},{{y:860,opacity:0,duration:.32,ease:"power1.out"}},{start:.4f});'
    return f'tl.fromTo("{path}",{{scaleX:1}},{{scaleX:0,duration:.26,ease:"power2.out"}},{start:.4f});'
