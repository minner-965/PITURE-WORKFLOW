"""Build and version a fifteen-film selection and its portable handoff files."""

import csv
from datetime import datetime
import io
from pathlib import Path
import uuid
from matching import catalog, match_batch, report
from model import STRING, arr, obj, progress
from scripts import approved_pool, combo_drafts, combo_seconds, local_check, review_many, select_combos, validate_selection
from store import DATA, atomic, dump, fingerprint, policy_key, save_ref


def config_key(cfg):
    return fingerprint([policy_key(cfg), cfg["voices"], cfg["mapping"], cfg["threshold"]])


def check_batch(ref, cfg):
    drafts = approved_pool(ref, cfg)
    b = ref.get("batch")
    if not b or b["config"] != config_key(cfg):
        raise ValueError("当前审批或素材配置已有变化，请重新选片")
    from factory_endings import is_factory_brand
    validate_selection(b["rows"], ref, measured=is_factory_brand(cfg))
    return b, drafts


def title_scope_hits(title,tags,cfg):
    from factory_endings import is_factory_brand
    if not is_factory_brand(cfg):return []
    text=title+' '+ ' '.join(tags)
    excluded=('包装','条包','封箱','标签','纸盒','封口','旋盖','外盒','装箱','口罩')
    return [word for word in excluded if word in text]


def headline(model, rows, drafts, cfg):
    for start in range(0, len(rows), 5):
        subset = rows[start : start + 5]
        ids = [f"n{start + i + 1}" for i in range(len(subset))]
        texts = {k: "".join(combo_drafts(r["keys"], drafts, r.get("ending_variant"))[part]["text"] for part in r["keys"]) for k, r in zip(ids, subset)}
        progress(f"生成并审查第 {start + 1} 至 {start + len(subset)} 条标题与话题")
        schema = obj(**{k: obj(title=STRING, tags=arr(STRING)) for k in ids})

        def validate(answer):
            for k in ids:
                item = answer[k]
                if (
                    not isinstance(item["title"], str)
                    or not item["title"].strip()
                    or not isinstance(item["tags"], list)
                    or not 1 <= len(item["tags"]) <= 5
                    or not all(isinstance(t, str) and t.strip("# ") for t in item["tags"])
                ):
                    raise ValueError("每条须有一个标题和 1–5 个话题")
                if title_scope_hits(item['title'],item['tags'],cfg):
                    raise ValueError('标题和话题须聚焦食品原料、制程、检测或采购，不得以包装为主题')

        answer = model.ask(
            "逐条依据口播拟一个简短的中文标题和 1–3 个紧贴实际内容的话题。避免任何功效、承诺或未经证实的数字。"
            + ("面向食品生产、原料和检测，不写包装、条包、标签、封箱或口罩主题。" if __import__('factory_endings').is_factory_brand(cfg) else "")
            + "品牌："
            + dump(cfg["brand"])
            + "。口播："
            + dump(texts),
            schema,
            validate,
        )
        reviews = review_many(
            model, {k: answer[k]["title"] + " " + " ".join(answer[k]["tags"]) for k in ids}, cfg
        )
        for k, r in zip(ids, subset):
            r.update(title=answer[k]["title"].strip(), tags=answer[k]["tags"], review=reviews[k])


def clear_factory_material(batch,drafts,cfg,reason='现场跨片计划尚未完成，尚无可用选镜结果'):
    from matching import group_for
    from scripts import seconds
    for row in batch['rows']:
        actual=combo_drafts(row['keys'],drafts,row.get('ending_variant'))
        row['material']=[{'group':group_for(actual[k],cfg['mapping']),'shots':[],
                          'missing':round(seconds(actual[k]['text']),2),'hint':'等待现场食品素材规划'} for k in row['keys']]
    batch['report']='# 素材需求清单\n\n'+reason+'。\n'
    batch.pop('factory_plan_snapshot',None)


def apply_factory_plan(batch,drafts,cfg,requests):
    """Project the actual onsite plan into every daily UI/CSV material slot."""
    from matching import group_for
    from render import voice_lines
    if len(requests)!=len(batch['rows']):raise ValueError('现场计划数量与批次不符')
    report=['# 现场素材计划','','已按当前食品生产范围完成预规划；尚需成片复核。','']
    for index,(row,req) in enumerate(zip(batch['rows'],requests),1):
        actual=combo_drafts(row['keys'],drafts,row.get('ending_variant'));cursor=0;material=[]
        report.append(f"## {index:02d} {row['title']}")
        for key in row['keys']:
            count=len(voice_lines(actual[key]['text']));cues=req['subtitles'][cursor:cursor+count]
            if len(cues)!=count:raise ValueError('现场字幕和已审段落不一致')
            begin,end=cues[0]['first'],cues[-1]['last'];selected=[]
            for s in req['shots']:
                first=max(begin,s['first']);last=min(end,s['last'])
                if first>=last:continue
                ratio=(s['end']-s['start'])/(s['last']-s['first']);start=s['start']+(first-s['first'])*ratio;duration=(last-first)*ratio
                selected.append({'id':s['sha256'],'sha':s['sha256'],'file':s['file'],'start':start,'length':(last-first)/25,'source_duration':duration,'label':s.get('label','')})
            material.append({'group':group_for(actual[key],cfg['mapping']),'shots':selected,'missing':0,'hint':'现场已核素材；以实际成片侧车为准'})
            cursor+=count
        row['material']=material
        report.extend(f"- {Path(s['file']).name} {s['start']:.2f}–{s['end']:.2f}秒 {s.get('label','')}" for s in req['shots'])
        report.append('')
    batch['report']='\n'.join(report)+'\n';batch['factory_plan_snapshot']=requests


def plan(db, ref, cfg, model):
    drafts = approved_pool(ref, cfg)
    from factory_endings import is_factory_brand
    if is_factory_brand(cfg):
        # Prepare the actual approved narration before choosing duration-constrained combinations.
        from contextlib import ExitStack
        from render import Speech,voice_lines
        from factory_auto import voice_alternatives
        alternatives=voice_alternatives();texts=set()
        for h in (f'H{i}' for i in range(1,6)):
            for m in (f'M{i}' for i in range(1,6)):
                for e in (f'E{i}' for i in range(1,6)):
                    resolved=combo_drafts([h,m,e],drafts)
                    texts.update(line for key in (h,m,e) for line in voice_lines(resolved[key]['text']))
        with ExitStack() as stack:
            speaker=Speech(stack)
            for voice in cfg['voices']:
                for text in sorted(texts):
                    if (voice,text) not in alternatives:speaker.record(voice,text)
    batch = {
        "id": datetime.now().strftime("%Y%m%d") + "-" + uuid.uuid4().hex[:8],
        "rows": select_combos(cfg["voices"], ref, measured=is_factory_brand(cfg)),
        "overrides": {},
        "cue_matching": True,
        "config": config_key(cfg),
    }
    headline(model, batch["rows"], drafts, cfg)
    if is_factory_brand(cfg):
        clear_factory_material(batch,drafts,cfg)
    else:
        items = catalog(db, cfg)
        match_batch(batch["rows"], drafts, items, cfg)
        batch["report"] = report(batch["rows"], items, cfg)
    ref["batch"] = batch
    return save_ref(db, ref)


def refresh(db, ref, cfg):
    batch, drafts = check_batch(ref, cfg)
    from factory_endings import is_factory_brand
    if is_factory_brand(cfg):
        clear_factory_material(batch,drafts,cfg)
    else:
        items = catalog(db, cfg)
        match_batch(batch["rows"], drafts, items, cfg, batch["overrides"])
        batch["report"] = report(batch["rows"], items, cfg)
    return save_ref(db, ref)


def check_titles(batch, cfg, drafts):
    for r in batch["rows"]:
        full = "".join(combo_drafts(r["keys"], drafts, r.get("ending_variant"))[k]["text"] for k in r["keys"])
        title = r["title"] + " " + " ".join(r["tags"])
        if title_scope_hits(r['title'],r['tags'],cfg):
            raise ValueError('标题或话题超出食品生产素材范围：'+r['title'])
        if (
            r["review"]["policy"] != policy_key(cfg)
            or r["review"]["level"] == "block"
            or any(h["level"] == "block" for h in local_check(title + "\n" + full, cfg["rules"], cfg))
        ):
            raise ValueError("请先修改被禁止的批次标题、话题或跨段口播：" + r["title"])


def output_dir(ref, batch):
    # Revisions are immutable snapshots, including after manual shot or title replacements.
    return DATA / "批次" / batch["id"] / ("版本-" + str(ref["rev"]))


def export_files(ref, cfg):
    b, drafts = check_batch(ref, cfg)
    check_titles(b, cfg, drafts)
    folder = output_dir(ref, b)
    rows = b["rows"]
    buffer = io.StringIO(newline="")
    csvout = csv.writer(buffer)
    csvout.writerow(
        ["序号", "钩子", "中段", "结尾", "音色", "预计秒", "标题", "话题", "素材计划", "参考模板", "审核状态"]
    )
    script = ["# " + ref["template"]["name"], ""]
    for i, r in enumerate(rows, 1):
        duration = r.get("measured_seconds", combo_seconds(r["keys"], drafts))
        tags = " ".join("#" + s.strip("# ") for s in r["tags"])
        csvout.writerow(
            [
                i,
                *r["keys"],
                r["voice"],
                round(duration, 2),
                r["title"],
                tags,
                dump(r["material"]),
                ref["template"]["name"],
                r["review"]["level"],
            ]
        )
        script += [
            f"## {i:02d} {r['title']}",
            "",
            " · ".join([*r["keys"], r["voice"], f"{duration:.1f} 秒"]),
            "",
            *(combo_drafts(r["keys"], drafts, r.get("ending_variant"))[k]["text"] + "\n" for k in r["keys"]),
            tags,
            "",
        ]
    atomic(folder / "manifest.csv", buffer.getvalue(), "utf-8-sig")
    atomic(folder / "scripts.md", "\n".join(script))
    atomic(folder / "素材需求清单.md", b["report"])
    return folder
