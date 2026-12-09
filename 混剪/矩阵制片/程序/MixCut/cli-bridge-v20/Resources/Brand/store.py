"""Durable reference library and versioned approvals for the matrix editor."""
from runtime_paths import path as runtime_path

import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile

HERE = Path(__file__).resolve().parent
# The GUI and CLI also ship this module under Resources/Brand. All copies use
# the workspace voice registry and the same production settings database.
ROOT = runtime_path('workspace')
FACTORY = ROOT / "万物荟/WWHP"
NATIVE = ROOT / "WHFactory/runtime/mixcut-store"
BIN = Path(os.environ.get("MIXCUT_CONTENT_BIN", ROOT / "矩阵制片/程序/MixCut/bin"))
default_prompts = BIN.parent / "Resources/Prompts"
if "MIXCUT_CONTENT_BIN" not in os.environ and (HERE.parent / "Prompts").is_dir():
    default_prompts = HERE.parent / "Prompts"
PROMPTS = Path(os.environ.get("MIXCUT_CONTENT_PROMPTS", default_prompts))
DATA = Path(os.environ.get("MIXCUT_CONTENT_DATA") or (
    ROOT/"矩阵制片/内容生产数据" if (ROOT/"矩阵制片/content/studio.py").is_file() else runtime_path("data_root")/"内容生产数据"))
RULE_FILE = Path(
    os.environ.get(
        "MIXCUT_CONTENT_RULES",
        str(Path(os.environ.get("APPDATA", DATA)) / "MixCut/compliance/forbidden_words.json"),
    )
)
RULES = json.loads((HERE / "forbidden_words.json").read_text("utf-8-sig"))
BRAND = {
    "name": "香港萬物薈",
    "selling_points": [
        "香港保健食品 OEM/ODM",
        "片剂、软胶囊、硬胶囊、粉剂及独立条包",
        "成熟配方合作或按客户要求定制",
        "打样、包装方案、标签核对、生产包装及出货",
    ],
    "proof_points": [],
    "audience": ["大健康品牌方", "渠道商", "跨境卖家", "想做自有品牌的创业者"],
    "call_to_action": ["私信获取报价", "私信获取样品方案", "合作咨询请直接私信"],
    "forbidden_notes": "面向企业采购。净化车间等级、证书名称、小批量定制和交付能力须由人员 A 核实后使用。不得宣称人体功效或虚构案例、资质、数字、交期。",
}
MAPPING = {
    "开头": {"types": ["噱头引入", "痛点"], "folders": ["开头"]},
    "工艺": {
        "types": ["产品方案", "效果展示", "产品使用教育"],
        "folders": ["工艺", "工厂制造", "工厂竖屏素材", "横屏剪辑素材"],
    },
    "细节": {"types": ["信任背书", "价格对比", "产品定位"], "folders": ["细节", "剂型"]},
    "结尾": {"types": ["行动号召", "活动福利"], "folders": ["结尾", "合作画面"]},
}
DEFAULTS = {
    "brand": BRAND,
    "enabled": False,
    "mapping": MAPPING,
    "threshold": 8,
    "voices": ["真真"],
    "writing_provider": "codex",
}
TYPES = [
    "噱头引入",
    "痛点",
    "产品方案",
    "效果展示",
    "信任背书",
    "价格对比",
    "活动福利",
    "行动号召",
    "产品定位",
    "产品使用教育",
    "过渡",
]


def dump(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def atomic(path, data, encoding="utf-8"):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temp = Path(file.name)
    try:
        temp.write_text(data, encoding)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def connect():
    DATA.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DATA / "content.sqlite3", timeout=30)
    db.row_factory = sqlite3.Row
    db.executescript("""
      PRAGMA journal_mode=WAL;
      CREATE TABLE IF NOT EXISTS settings(id INTEGER PRIMARY KEY CHECK(id=1), rev INTEGER NOT NULL, data TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS production_options(
          id INTEGER PRIMARY KEY CHECK(id=1), bgm_enabled INTEGER NOT NULL DEFAULT 1 CHECK(bgm_enabled IN (0,1)),
          sound_effects_enabled INTEGER NOT NULL DEFAULT 1 CHECK(sound_effects_enabled IN (0,1))
      );
      CREATE TABLE IF NOT EXISTS refs(id TEXT PRIMARY KEY, rev INTEGER NOT NULL, title TEXT NOT NULL, data TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS links(url TEXT PRIMARY KEY, ref TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS script_batches(id TEXT PRIMARY KEY, rev INTEGER NOT NULL, data TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS hash_cache(path TEXT PRIMARY KEY, size INTEGER, stamp INTEGER, sha TEXT);
      CREATE TABLE IF NOT EXISTS owned(sha TEXT, bucket TEXT, path TEXT NOT NULL, duration REAL NOT NULL,
                                        hint TEXT NOT NULL, PRIMARY KEY(sha,bucket));
    """)
    with db:
        db.execute("BEGIN IMMEDIATE")
        if "sound_effects_enabled" not in {r[1] for r in db.execute("PRAGMA table_info(production_options)")}:
            db.execute("ALTER TABLE production_options ADD COLUMN sound_effects_enabled INTEGER NOT NULL DEFAULT 1 CHECK(sound_effects_enabled IN (0,1))")
        db.execute("INSERT OR IGNORE INTO settings VALUES(1,0,?)", (dump(DEFAULTS),))
        db.execute("UPDATE settings SET data=json_remove(data, '$.quota') WHERE json_type(data, '$.quota') IS NOT NULL")
        if not RULE_FILE.exists():
            atomic(RULE_FILE, json.dumps(RULES, ensure_ascii=False, indent=2))
    return db


def configured_voices(db=None):
    """Read the enabled production voices without creating or migrating a database."""
    owned = db is None
    if owned:
        path = Path(os.environ.get("MIXCUT_CONTENT_DATA") or DATA) / "content.sqlite3"
        db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=30)
    try:
        row = db.execute("SELECT data FROM settings WHERE id=1").fetchone()
        if row is None:
            raise ValueError("内容库缺少音色设置")
        voices = json.loads(row[0]).get("voices")
        if not isinstance(voices, list) or not voices or len(set(voices)) != len(voices) or any(v not in ("真真", "杨平") for v in voices):
            raise ValueError("内容库音色设置无效")
        return list(voices)
    finally:
        if owned:
            db.close()


def production_voice(db, voice=None):
    voices = configured_voices(db)
    return voice if voice in voices else voices[0]


def require_enabled_voice(db, voice):
    if voice not in configured_voices(db):
        raise ValueError('成片音色未启用，需使用当前启用音色重新制作')


def rules():
    value = json.loads(RULE_FILE.read_text("utf-8-sig"))
    validate_rules(value)
    return value


def text_list(v, empty=False):
    return isinstance(v, list) and (bool(v) or empty) and all(isinstance(x, str) and x.strip() for x in v)


def validate_rules(v):
    if not isinstance(v, dict) or not isinstance(v.get("categories"), list):
        raise ValueError("词库须含 categories 分类列表")
    for c in v["categories"]:
        if (
            not isinstance(c, dict)
            or not c.get("name")
            or c.get("level") not in ("warn", "block")
            or not text_list(c.get("words"))
        ):
            raise ValueError("每个类别须有名称、warn/block 等级和词条")


def settings(db):
    row = db.execute("SELECT * FROM settings WHERE id=1").fetchone()
    options = db.execute("SELECT bgm_enabled FROM production_options WHERE id=1").fetchone()
    saved = json.loads(row["data"])
    saved.pop("quota", None)  # Defensive handling for settings written by older clients.
    saved.pop("material_download_limit", None)  # retired: every search result is downloaded
    return {**DEFAULTS, **saved, "rev": row["rev"], "rules": rules(),
            "bgm_enabled": options is None or bool(options[0]), "sound_effects_enabled": sound_effects_enabled(db)}


def sound_effects_enabled(db=None):
    """Read the factory option, including workspaces created before the switch existed."""
    if db is None:
        path = Path(os.environ.get("MIXCUT_CONTENT_DATA") or DATA) / "content.sqlite3"
        if not path.is_file():
            return True
        from contextlib import closing
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as connection:
            return sound_effects_enabled(connection)
    if "sound_effects_enabled" not in {r[1] for r in db.execute("PRAGMA table_info(production_options)")}:
        return True
    row = db.execute("SELECT sound_effects_enabled FROM production_options WHERE id=1").fetchone()
    return row is None or bool(row[0])


def set_sound_effects(db, enabled):
    if type(enabled) is not bool:
        raise ValueError("请选择特效音有或无")
    with db:
        db.execute("""INSERT INTO production_options(id,sound_effects_enabled) VALUES(1,?)
                      ON CONFLICT(id) DO UPDATE SET sound_effects_enabled=excluded.sound_effects_enabled""", (enabled,))


def set_background_music(db, enabled):
    if type(enabled) is not bool:
        raise ValueError("请选择是否添加配乐")
    with db:
        db.execute("""INSERT INTO production_options(id,bgm_enabled) VALUES(1,?)
                      ON CONFLICT(id) DO UPDATE SET bgm_enabled=excluded.bgm_enabled""", (enabled,))


def save_settings(db, cfg):
    b = cfg["brand"]
    if (
        not isinstance(b.get("name"), str)
        or not b["name"].strip()
        or not all(
            text_list(b.get(k), k == "proof_points")
            for k in ("selling_points", "proof_points", "audience", "call_to_action")
        )
    ):
        raise ValueError("请填写品牌名、卖点、受众和允许的引导话术；资质可留空")
    validate_rules(cfg["rules"])
    if set(cfg["mapping"]) != set(MAPPING) or any(
        not text_list(c.get("folders")) or not text_list(c.get("types")) or set(c["types"]) - set(TYPES)
        for c in cfg["mapping"].values()
    ):
        raise ValueError("四类映射均须填写文件夹关键词及有效镜头类型")
    if not 1 <= int(cfg["threshold"]) <= 999:
        raise ValueError("阈值取 1–999")
    if (
        not text_list(cfg["voices"])
        or set(cfg["voices"]) - {"真真", "杨平"}
        or len(set(cfg["voices"])) != len(cfg["voices"])
    ):
        raise ValueError("可选用已配置的杨平、真真音色，每项只填一次")
    data = {key: cfg.get(key, DEFAULTS[key]) for key in DEFAULTS}
    if data["writing_provider"] not in ('codex', 'configured'):
        raise ValueError('写作模型请选择 Codex 或设置中的 AI 服务')
    data["enabled"] = cfg["enabled"] is True
    with db:
        cur = db.execute(
            "UPDATE settings SET rev=rev+1,data=? WHERE id=1 AND rev=?", (dump(data), cfg["rev"])
        )
        if cur.rowcount != 1:
            raise ValueError("设置已被其他窗口更新，请刷新")
        if cfg["rules"] != rules():
            atomic(RULE_FILE, json.dumps(cfg["rules"], ensure_ascii=False, indent=2))
    return settings(db)


def set_writing_provider(db, provider):
    if provider not in ('codex', 'configured'):
        raise ValueError('写作模型请选择 Codex 或设置中的 AI 服务')
    with db:
        db.execute("UPDATE settings SET data=json_set(data,'$.writing_provider',?), rev=rev+1 WHERE id=1", (provider,))
    return provider


def policy_key(cfg):
    return fingerprint([cfg["brand"], cfg["enabled"], cfg["rules"]])


def sync_creative_plans(v2):
    """Project the group summary from its current variants."""
    if isinstance(v2, dict) and isinstance(v2.get("variants"), list):
        v2["creative_plans"] = [{k: v.get(k) for k in ("angle_type", "hook_type", "object", "opening")} for v in v2["variants"]]
    return v2


def load_ref(db, key):
    row = db.execute("SELECT * FROM refs WHERE id=?", (key,)).fetchone()
    if not row:
        raise ValueError("请先选择对标视频")
    ref = {**json.loads(row["data"]), "id": key, "rev": row["rev"]}
    sync_creative_plans(ref.get("v2"))
    return ref


def save_ref(db, ref):
    sync_creative_plans(ref.get("v2"))
    payload = {k: v for k, v in ref.items() if k not in ("id", "rev")}
    with db:
        cur = db.execute(
            "UPDATE refs SET rev=rev+1,title=?,data=? WHERE id=? AND rev=?",
            (ref["title"], dump(payload), ref["id"], ref["rev"]),
        )
        if cur.rowcount != 1:
            raise ValueError("对标内容已被其他操作更新，请刷新后重试")
    ref["rev"] += 1
    return ref
