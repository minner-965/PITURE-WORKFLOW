"""Match approved scripts to owned footage and explain shortages."""

from collections import Counter
import json
import hashlib
import os
import re
from pathlib import Path
import sqlite3
from store import DATA, FACTORY, NATIVE, sha
from compliance import normalized
from benchmarks import VIDEO, probe

SUGGEST = {
    "开头": "实拍采购人员看样、提出问题或两种样品并列的竖屏开场。",
    "工艺": "实拍称料、分料、压片、灌装或包装交接，每个动作留一条完整镜头。",
    "细节": "实拍剂型、包材规格或标签核对的近景。流程说明可补 AI 示意图并标明示意。",
    "结尾": "实拍样品移交、商务会谈或团队交接，留出字幕空间。",
}


# Confirmed non-food production assets are excluded by identity, not generic
# terms such as masks worn by staff in a food factory.
# The maintained inventory follows the code into the desktop bundle.
_POLICY_FILE = Path(__file__).with_name('factory_excluded_media.json')
EXCLUDED_MEDIA_HASHES = {entry['sha256'].lower() for entry in json.loads(_POLICY_FILE.read_text('utf-8-sig'))['items']}
_INTERVAL_FILE = Path(__file__).with_name('factory_excluded_intervals.json')
EXCLUDED_INTERVALS = json.loads(_INTERVAL_FILE.read_text('utf-8-sig'))['sources']

EXCLUDED_REFERENCE_IDS = {'7a7aa4f944221fcf0a6c9fb48ed60e6aed5629c6c075b3d817f4c8c6ad519889', '7511330419301027098', '538d2bfc95e35bfff24f00a0f3c8b462fd020a4b6daf16e8d5890a246262764d', '7706043275124379343', '52a3bde08f55fd5104453a53ddfdd2b4f8321b2ae3f9bb32b1b05e9c51a1bef5', '7613238459922539876', '9f86cd1990ea41425f4b8d96920acc9d59f2fb3b23cdaf50bcb053d5537d5c70', '7480851215664827687', '7511330419301027098', '7a7aa4f944221fcf0a6c9fb48ed60e6aed5629c6c075b3d817f4c8c6ad519889'}
EXCLUDED_REFERENCE_IDS.update({
    '49532636c56a0ff4358b9bdf4a3670cf862e0f0f3d9b51e15ce60fc48ef7866e', '7603700082059332890',
    '1d1cd880333c744854317f7ce62dfc24d1ec74993f9ff45f021485b69d12d648',
    '6c8928b40361652f154b934e7d7bc0c509f438c94a0d2b9a5b6c7678f8e3a5a1',
    '42e875e82b2b250c1530da592740c36b5162d1fb0709500c8bfcd908a4e772ba',
    'cfa3fd287a6a5ea097de5ce7a6482387c1132ce61607e23f3d89c0ae9b7d7b4e',
    '64be26647590fb70c222a1a6f33192e4bd6899c07775e2a6255d9fa2814adf4e',
    '678a98416ff691c0b3396264c56e7e4798e6ea7a51785a166d2b62b25a6457c9', '7646333706688286004',
    'b90d88f50e675c9ee99dd3472358a38ae7e2bb1428c55d9ce72d598d0aa9607c',
    '7712386024122387775', '0c654bf1ad58c998d6bbc26bb514430a92708f46d51127473cc158965fb2baf3',
    '7705628058959388106', '7393232737055919375', '7540193177005837614', '7373876570529860874', '7446340983454846227', '7496070486628011290',
    '7639344168048872713',
    '7713841781665846011', '8d8543c6d95f269e3495724767869b4aa6ca39f5a0f16034da269d4aa97be51c',
    '7677802279650479387', 'f3becccda806c7cdf792ea9fc170542db6bbe8227b6fd04ed2cf7e182381995c',
    '7457389722059443513', 'f777f1a3a36e4849f399de8beb2e6d52fa4c91005271e8acc641286b6e772701',
    '7553195614180281646', '261e718bd6bc8c407b299fa59bb116237b8e808f81c737bc01c03b95112703c3',
    '7612060245091728506', '734abcd018ad9b80264feb715811acf0bfeeb50ed924008b57c9198731eb59d0',
})
EXCLUDED_SCIENCE_FOLDERS = {'手术镜头（剪辑','输液（剪辑','测血糖（成品','关节不适（剪辑','咽部不适（剪辑','感冒发烧（剪辑','掉头发（剪辑','腰部不适（剪辑','器官（剪辑'}

def excluded_factory_intervals(reference_id):
    """Reviewed excluded intervals; keep the remaining real production scenes."""
    extra = tuple(tuple(x) for x in EXCLUDED_INTERVALS.get(str(reference_id), ()))
    if str(reference_id) == '7595167837032419060':
        return ((37.93, 40.33), (58.20, 61.57)) + extra
    return extra


def excluded_factory_shot(reference_id, start, end):
    return any(float(start) < b and float(end) > a for a, b in excluded_factory_intervals(reference_id))


def excluded_factory_media(path, digest=None, source_title=''):
    candidate = Path(path)
    parts = candidate.parts
    metadata = candidate.parent / '来源.json'
    if metadata.is_file():
        try:
            origin = json.loads(metadata.read_text('utf-8-sig'))
            if isinstance(origin, dict):
                source_title = source_title or str(origin.get('标题') or '')
                for shot in origin.get('镜头', []) or []:
                    if isinstance(shot, dict) and shot.get('file') == candidate.name and excluded_factory_shot(origin.get('作品ID'), shot.get('start', 0), shot.get('end', 0)):
                        return True
                if str(origin.get('对标库ID') or '') in EXCLUDED_REFERENCE_IDS or str(origin.get('作品ID') or '') in EXCLUDED_REFERENCE_IDS:
                    return True
        except (OSError, ValueError, TypeError):
            pass
    # A production object and production action must be explicit in one path
    # component or source title. Wearing a mask is not mask production.
    pattern = re.compile(r'(?<!戴)(?:医用口罩|无纺布口罩|口罩)(?:的|自动|全自动|专用|工厂|设备|机|贴牌|代工){0,3}(?:生产线|生产|制造|加工|压制|纺布|代工)|(?:生产|制造|加工|压制)(?:医用口罩|无纺布口罩|口罩)|膏药(?:的|贴牌|代工|生产|加工|工厂){0,3}(?:生产|制造|加工|贴牌|代工)|(?:生产|制造|加工|贴牌|代工)膏药')
    named_nonfood = any(pattern.search(str(part)) for part in (*parts, source_title))
    generated = any(re.search(r'(?i)AI生成|人工智能生成|虚拟工厂', str(part)) for part in (*parts, source_title))
    return (named_nonfood or generated or bool(digest and digest.lower() in EXCLUDED_MEDIA_HASHES)
            or any(part in EXCLUDED_SCIENCE_FOLDERS for part in parts)
            or any(any(ref in part for ref in EXCLUDED_REFERENCE_IDS) for part in parts))


def eligible_factory_sha(digest):
    """Network footage requires verified scene-level food and cleanup evidence."""
    from factory_product_scope import eligible
    try:
        data = json.loads((DATA / '食品生产素材内容核查.json').read_text('utf-8-sig'))
        return any(str(item.get('sha256','')).lower() == str(digest).lower() and eligible(item)
                   for item in data.get('items', []) if isinstance(item, dict))
    except (OSError, ValueError, TypeError):
        return False


def verified_hash(db, path):
    st = path.stat()
    row = db.execute(
        "SELECT sha FROM hash_cache WHERE path=? AND size=? AND stamp=?",
        (str(path), st.st_size, st.st_mtime_ns),
    ).fetchone()
    if row:
        return row[0]
    digest = sha(path)
    db.execute(
        "INSERT OR REPLACE INTO hash_cache VALUES(?,?,?,?)", (str(path), st.st_size, st.st_mtime_ns, digest)
    )
    return digest


def import_owned(db, paths, group, hint, cfg):
    if group not in cfg["mapping"]:
        raise ValueError("请选择自有素材类别")
    results = []
    for path in map(Path, paths):
        try:
            path = path.resolve(strict=True)
            if path.suffix.lower() not in VIDEO:
                raise ValueError("请选择视频文件")
            digest = sha(path)
            if excluded_factory_media(path, digest):
                raise ValueError("该素材不属于食品或保健食品工厂选镜范围")
            duration, kinds = probe(path)
            if "video" not in kinds:
                raise ValueError("没有视频轨")
            with db:
                db.execute("BEGIN IMMEDIATE")
                if db.execute("SELECT 1 FROM refs WHERE id=?", (digest,)).fetchone():
                    raise ValueError("这条视频已登记为对标原片")
                db.execute(
                    "INSERT INTO owned VALUES(?,?,?,?,?) ON CONFLICT(sha,bucket) DO UPDATE SET "
                    "path=excluded.path,hint=excluded.hint,duration=excluded.duration",
                    (digest, group, str(path), duration, hint.strip()),
                )
            results.append({"url": str(path), "status": "成功", "reason": group})
        except (ValueError, OSError) as exc:
            results.append({"url": str(path), "status": "失败", "reason": str(exc)})
    return results


def catalog(db, cfg, include_ungrouped=False):
    excluded = {r[0] for r in db.execute("SELECT id FROM refs")}
    mapping = cfg.get("mapping", {})
    found = {}

    def add(path, start, end, text, types, folders, assigned=None, recorded_hash=None):
        path = Path(path)
        if (
            end - start < 0.5
            or not path.is_file()
            or path.resolve().is_relative_to((DATA / "references").resolve())
        ):
            return
        groups = (
            [assigned]
            if assigned
            else [
                group
                for group, rule in mapping.items()
                if set(types) & set(rule["types"])
                or (not types and any(s in folders for s in rule["folders"]))
            ]
        )
        if not groups and not include_ungrouped:
            return
        digest = verified_hash(db, path)
        if digest in excluded or excluded_factory_media(path, digest):
            return
        if recorded_hash and digest != recorded_hash:
            if assigned:
                return  # Manually registered file was replaced; it must be identified again.
            end, kinds = probe(path)
            if "video" not in kinds:
                return
        key = f"{digest}@{start:.3f}-{end:.3f}"
        if key not in found:
            found[key] = {
                "id": key,
                "file": str(path),
                "sha": digest,
                "start": start,
                "end": end,
                "groups": groups,
                "types": types,
                "text": text,
            }
        else:
            old = found[key]
            old["groups"] = sorted(set(groups + old["groups"]))
            old["text"] += " " + text
            old["types"] = sorted(set(types + old["types"]))

    index = Path(
        os.environ.get("MIXCUT_CONTENT_INDEX", FACTORY / "run/factory/work/wanwuhui_1125/素材库索引.json")
    )
    native = Path(os.environ.get("MIXCUT_CONTENT_NATIVE_DB", NATIVE / "mixcut.db"))
    with db:
        if index.exists():
            for item in json.loads(index.read_text("utf-8-sig"))["media"]:
                if item["kind"] == "video":
                    relative = Path(item["relative"])
                    # Network originals have multiple scenes; only indexed split shots
                    # are safe for automatic selection. Native semantic segments are
                    # handled separately below.
                    if include_ungrouped and "网络素材" in str(item["path"]) and not relative.stem.lower().startswith("shot_"):
                        continue
                    add(
                        item["path"],
                        0.0,
                        float(item.get("duration") or 0),
                        " ".join(str(item.get(k) or "") for k in ("description", "visual", "text", "tags")) + " " + relative.stem,
                        [],
                        str(relative.parent),
                        recorded_hash=item.get("sha256"),
                    )
        for digest, group, path, length, hint in db.execute(
            "SELECT sha,bucket,path,duration,hint FROM owned"
        ):
            add(path, 0.0, length, Path(path).stem + " " + hint, [], "", group, digest)
        if native.is_file():
            with sqlite3.connect(native.resolve().as_uri() + "?mode=ro", uri=True) as library:
                for path, a, b, types, words, visual in library.execute("""
                    SELECT v.LocalPath,s.StartTime,s.EndTime,s.SemanticTypesJson,s.Text,s.VisualDescription
                    FROM Segments s JOIN Videos v ON s.VideoId=v.Id"""):
                    add(
                        path,
                        a,
                        b,
                        (words or "") + " " + (visual or ""),
                        json.loads(types or "[]"),
                        str(Path(path).parent),
                    )
    return found


def group_for(row, mapping):
    kind = row["id"][0]
    if kind in "HE":
        return {"H": "开头", "E": "结尾"}[kind]
    return "细节" if row["shot"] in mapping["细节"]["types"] else "工艺"


def keywords(text):
    value = normalized(text)
    return {value[i : i + 2] for i in range(len(value) - 1)}


def report(rows, items, cfg):
    text = [
        "# 素材需求清单",
        "",
        f"每类目标至少 {cfg['threshold']} 个可用镜头。",
        "",
        "| 类别 | 可用镜头 | 待补充 |",
        "| --- | ---: | ---: |",
    ]
    notes = []
    for group in cfg["mapping"]:
        count = sum(group in c["groups"] for c in items.values())
        shortage = max(0, cfg["threshold"] - count)
        text.append(f"| {group} | {count} | {shortage} |")
        lacking = [
            (i + 1, k, p)
            for i, r in enumerate(rows)
            for k, p in zip(r["keys"], r["material"])
            if p["group"] == group and p["missing"] > 0.001
        ]
        if shortage or lacking:
            examples = list(
                dict.fromkeys(p["hint"] for r in rows for p in r["material"] if p["group"] == group)
            )
            notes += [f"## {group}", "", SUGGEST[group], ""]
            notes += ["- " + s for s in examples[:5]]
            notes += [f"- 第 {i:02d} 条 {k} 缺 {p['missing']:.1f} 秒可用画面。" for i, k, p in lacking]
            notes.append("")
    summary = "当前批次各类库存及预计配音画面覆盖均已达标。" if rows else "当前各类库存均已达到镜头数量目标。"
    return "\n".join(text + [""] + (notes or [summary, ""]))
