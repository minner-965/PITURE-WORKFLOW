"""Rebuild Step 12 legacy annotations from central classification rules.

Run with --apply to update only generated annotations and write the report.
"""
import argparse
import collections
import copy
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / '矩阵制片' / 'content'))
from store import DATA, atomic
from factory_replenish import _registration_lock
from factory_product_scope import _LEGACY_AUTO, classify_scene, eligible, legacy_automatic_approved, source_context

PATH = DATA / '食品生产素材内容核查.json'
REPORT = DATA / '补素材批次' / 'step12-历史素材标签核对.json'


def annotation(item):
    description = str(item.get('description') or '').strip()
    # A context must come from the same row's traceable title and URL; a file
    # name, broad category, or unrelated source is not factory evidence.
    context = source_context(item.get('source_title'), item.get('source_url'))
    result = classify_scene(description, factory_context=context)
    forms = result.get('dosage_tags', [])
    stages = result.get('stage_tags', [])
    processes = result.get('process_tags', [])
    # Explicit dosage words alone do not establish food use.
    if result['reason'] in ('食品用途未确认', '画面剂型与已核工厂范围冲突'):
        forms, processes = [], []
    return {'dosage_tags': forms, 'stage_tags': stages, 'process_tags': processes,
            'status': '已分类' if forms and stages and result['eligible'] else '待分类',
            'evidence': {'field':'description','text':description,
                         'factory_context':context, 'classification_reason':result['reason'],
                         'method':'factory_product_scope.classify_scene；仅使用同条记录的来源标题和网址'}}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    with _registration_lock():
        doc = json.loads(PATH.read_text(encoding='utf-8-sig'))
        items = doc['items']
        baseline = copy.deepcopy(items)
        for item in baseline:
            item.pop('legacy_classification', None)
        before = [eligible(x) for x in baseline]
        changed = 0
        preserved = []
        for item in items:
            sha = item.get('sha256')
            if sha in _LEGACY_AUTO:
                marker = {'source_sha256':sha, 'visual_sha256':_LEGACY_AUTO[sha]}
                if item.get('legacy_approved_scope') != marker:
                    item['legacy_approved_scope'] = marker
                    changed += 1
                if not legacy_automatic_approved(item):
                    raise RuntimeError('历史批准凭据不符：' + sha)
                preserved.append(sha)
            new = annotation(item)
            if item.get('legacy_classification') != new:
                item['legacy_classification'] = new
                changed += 1
        after = [eligible(x) for x in items]
        for item, a, b in zip(items, before, after):
            if a != b and not (b and item.get('sha256') in preserved):
                raise RuntimeError('补标改变了素材可用性，已中止')
        counts = {key: collections.Counter() for key in ('dosage','stage','combination','status')}
        for item in items:
            a = item['legacy_classification']
            forms = a.get('dosage_tags') or ['待分类']
            stages = a.get('stage_tags') or ['待分类']
            counts['dosage'].update(forms)
            counts['stage'].update(stages)
            counts['combination'].update(f'{f}／{s}' for f in forms for s in stages)
            counts['status'].update([a['status']])
        report = {'source':str(PATH),'total':len(items),'changed':changed,
                  'availability_before':sum(before),'availability_after':sum(after),
                  'preserved_approval_sha256':preserved,
                  'availability_comparison':[{'sha256':x.get('sha256'),'start':x.get('start'),'end':x.get('end'),
                                              'before':a,'after':b} for x,a,b in zip(items,before,after)],
                  'counting':'每条素材可有多个标签；组合为同条素材内标签的笛卡尔积，不代表互斥或可直接使用。',
                  **{k:dict(sorted(v.items())) for k,v in counts.items()}}
        if args.apply:
            atomic(PATH,json.dumps(doc,ensure_ascii=False,indent=2))
            atomic(REPORT,json.dumps(report,ensure_ascii=False,indent=2))
        print(json.dumps({k:v for k,v in report.items() if k != 'availability_comparison'},ensure_ascii=False,indent=2))

if __name__ == '__main__':
    main()
