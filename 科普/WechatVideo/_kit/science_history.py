"""Compare one science treatment with the last 100 pictures and the complete score history."""
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
from contextlib import contextmanager

KIT = Path(__file__).resolve().parent
SERIES = KIT.parent / "work/account-series/2025-2026"
REGISTRY = SERIES / "科普创作登记.sqlite3"
FF = KIT.parent / "work/hyperframes-tools/ffmpeg/bin/ffmpeg.exe"
PROBE = FF.with_name("ffprobe.exe")
AXES = ("opening", "main", "reveal", "transition", "ending")
POLICY = "科普逐篇创作-v1"
sys.path.append(str(KIT.parent / "work/revision-tools/pylib"))


class RepeatError(ValueError):
    def __init__(self, reason, domain="visual"):
        super().__init__(reason)
        self.domain = domain


def read(path):
    return json.loads(Path(path).read_text("utf-8-sig"))


def save(path, obj):
    path = Path(path)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, encoding="utf8", delete=False) as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")
    try:
        os.replace(f.name, path)
    finally:
        Path(f.name).unlink(missing_ok=True)


def digest(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


@contextmanager
def transaction(registry=REGISTRY):
    db = sqlite3.connect(registry, timeout=60)
    try:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS works (id TEXT PRIMARY KEY, stage TEXT NOT NULL, stamp REAL NOT NULL, sha TEXT, data TEXT NOT NULL)")
        db.execute("CREATE INDEX IF NOT EXISTS works_sha ON works(sha)")
        yield db
        db.commit()
    finally:
        db.close()


def put(db, key, phase, stamp, sha, record):
    db.execute("INSERT INTO works VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET stage=excluded.stage, stamp=excluded.stamp, sha=excluded.sha, data=excluded.data",
               (key, phase, stamp, sha, json.dumps(record, ensure_ascii=False, separators=(",", ":"))))


def key_for(ep):
    plan = read(Path(ep)/"plan.json")
    return str(plan["account"]) + "/" + str(plan.get("articleId") or plan["source"])


def history(db, key):
    return [json.loads(r[0]) for r in db.execute(
        "SELECT data FROM works WHERE id<>? AND (stage<>'reserved' OR stamp>?) ORDER BY stamp DESC,id",
        (key, time.time()-24*3600))]


def baseline(source, registry=REGISTRY):
    """Only the explicit initial import reads the old films. Existing proofs are never edited."""
    rows = read(source)["records"]
    folder = KIT.parents[1]/"矩阵成片/02-公众号科普"
    if {str(Path(r["video"]).resolve()) for r in rows} != {str(p.resolve()) for p in folder.glob("*.mp4")}:
        raise ValueError("历史采集未覆盖矩阵目录内每个实际文件")
    with transaction(registry) as db:
        for row in rows:
            film = Path(row["video"])
            sha = row["sha256"]
            if not row.get("visual", {}).get("frames") or not row.get("audio", {}).get("chroma_sequence") or digest(film)!=sha:
                raise ValueError("历史视听采集不完整或文件已换版："+film.name)
            if row.get("delivery") and row["delivery"][2] != sha:
                raise ValueError("交付记录与实际历史成片不同："+film.name)
            data = dict(row, title=film.stem, stage="legacy", sha=sha, direction=row.get("direction",{}))
            put(db,"archive/"+sha,"legacy",film.stat().st_mtime,sha,data)


def assert_seeded(db):
    if not db.execute("SELECT 1 FROM works WHERE stage='legacy' LIMIT 1").fetchone():
        raise ValueError("请先完成已有正式科普片的历史采集和登记")


def policy():
    return read(SERIES/"制作规则.json")["科普创作"]


def same_axes(a, b):
    # Reusable footage framing is a delivery convention, not a creative axis.
    import re
    def meaningful(value):
        text=re.sub(r'细边圆角画框|纯色背景|实拍画框|圆角边框|装饰边框|画框|圆角|细边','',str(value))
        return re.sub(r'[\s，。；、：:,.!?！？]+','',text).casefold()
    return [k for k in AXES if a.get(k) and b.get(k) and meaningful(a[k])==meaningful(b[k])]


def prepare(ep, direction, score=None, registry=REGISTRY):
    if not all(str(direction.get("axes",{}).get(k,"")).strip() for k in AXES) or not direction.get("reason") or not direction.get("reference"):
        raise ValueError("逐篇选型须写明五项变化、原文理由与参考")
    key = key_for(ep)
    with transaction(registry) as db:
        assert_seeded(db)
        recent = history(db,key)
        active = [r for r in recent if r.get("stage")=="reserved"]
        latest = [r for r in recent if r.get("stage")!="reserved"][:policy()["画面回看条数"]]
        for item in active+latest:
            old = item.get("direction") or {}
            if (old.get("id")==direction["id"] or
                    len(AXES)-len(same_axes(direction["axes"],old.get("axes",{})))<policy()["至少不同项"]):
                raise RepeatError("选型和既有或在制作品重复："+item["title"])
        cur = db.execute("SELECT stage,data FROM works WHERE id=?",(key,)).fetchone()
        rec = dict(title=read(Path(ep)/"plan.json")["title"], episode=str(Path(ep).resolve()), direction=direction, stage="reserved")
        if not cur or cur[0]=="reserved":
            put(db,key,"reserved",time.time(),None,rec)
        return dict(compared=len(latest),reserved=len(active))


def music_similarity(a, b):
    import numpy as np
    from scipy.spatial.distance import jensenshannon
    def sequence(x, frames=88):
        arr=np.asarray(x["chroma_sequence"],float)
        row=np.linspace(0,len(arr)-1,frames)
        q=np.column_stack([np.interp(row,np.arange(len(arr)),arr[:,i]) for i in range(12)])
        q -= q.mean(1,keepdims=True)
        return q/np.maximum(np.linalg.norm(q,axis=1,keepdims=True),.00001)
    x,y=sequence(a),sequence(b)
    # Compare symmetric temporal offsets after duration normalization and all semitone shifts.
    best=0.
    for k in range(12):
        shifted=np.roll(y,k,axis=1)
        for delay in (-2,-1,0,1,2):
            i=max(0,delay);j=max(0,-delay);length=len(x)-abs(delay)
            best=max(best,float((x[i:i+length]*shifted[j:j+length]).sum(1).mean()))
    def closeness(k):
        u=np.asarray(a[k],float)+1e-9;v=np.asarray(b[k],float)+1e-9
        return float(1-jensenshannon(u/u.sum(),v/v.sum(),base=2))
    return dict(harmony=round(best,4),melodyIntervals=round(closeness("melody_interval_hist"),4),timbre=round(closeness("timbre"),4))


def visually_same(a,b):
    from science_fingerprints import compare
    differences=compare(a,b)
    # Each threshold is in decoded pixel-feature units, independent of template labels.
    comparable=[("opening","opening",.19),("main","main",.19),("reveal","information_edges",.009),
                ("transition","transitions_motion",.020),("ending","ending",.19)]
    matched=[k for k,metric,tol in comparable if differences[metric]<=tol]
    return matched,{metric:differences[metric] for _,metric,_ in comparable}


def postrender(ep, video, music, registry=REGISTRY, report_path=None):
    from science_fingerprints import fingerprint, audio
    ep=Path(ep);video=Path(video);music=Path(music)
    direction=read(ep/"创作方向.json");score=read(ep/"配乐创作.json")
    plan=read(ep/"plan.json");key=key_for(ep)
    sha=digest(video);music_sha=digest(music)
    review_file=ep/"配乐听感核对.json"
    sound_review=read(review_file) if review_file.is_file() else {}
    if sound_review.get("musicSHA256") and (sound_review.get("musicSHA256")!=music_sha or sound_review.get("decision")!="通过"):
        raise RepeatError("当前音轨与本篇通过的配乐复核不符","music")
    picture_qc=read(ep/"画面质检.json")
    if picture_qc.get("qcVersion")!=5 or not picture_qc.get("animationEvidence") or not 1<=len(picture_qc.get("footageFraming",[]))<=3 or not all(item.get("passed") for item in picture_qc["footageFraming"]) or not picture_qc.get("passed") or picture_qc.get("videoSHA256")!=sha:
        raise ValueError("成片缺少对应的解码画面质检")
    visual=fingerprint(video,str(FF),str(PROBE))
    sound=audio(music,str(FF),mode="mono")
    with transaction(registry) as db:
        assert_seeded(db)
        previous=history(db,key)
        released=[r for r in previous if r.get("stage")!="reserved"]
        comparison=[]
        for old in released[:policy()["画面回看条数"]]:
            matches,measured=visually_same(visual,old["visual"])
            matches=sorted(set(matches)|set(same_axes(direction["axes"],(old.get("direction") or {}).get("axes",{}))))
            comparison.append(dict(title=old["title"],different=5-len(matches),same=matches,measurements=measured))
            if len(AXES)-len(matches)<policy()["至少不同项"] or old.get("sha")==sha:
                raise RepeatError("实际画面与《"+old["title"]+"》差异少于四项（"+",".join(matches)+"）")
        audio_comparison=[]
        for old in released:
            sim=music_similarity(sound,old["audio"])
            audio_comparison.append(dict(title=old["title"],**sim))
            if (old.get("music_sha")==music_sha or (sim["harmony"]>=.83 and sim["melodyIntervals"]>=.86 and sim["timbre"]>=.79)):
                raise RepeatError("实际配乐与《"+old["title"]+"》相近","music")
        report=dict(policy=POLICY,filmSHA256=sha,musicSHA256=music_sha,timingSHA256=digest(ep/"timing.json"),directionSHA256=digest(ep/"创作方向.json"),musicPlanSHA256=digest(ep/"配乐创作.json"),frameCount=visual["frames"],verification="passed",
                    musicReviewSHA256=digest(review_file) if review_file.is_file() else None,
                    visualProjectSHA256=digest(ep/"visual-project.json"),pictureQCSHA256=digest(ep/"画面质检.json"),shots=picture_qc["shots"],boundaries=picture_qc["boundaries"],animationEvidence=picture_qc["animationEvidence"],footageFraming=picture_qc["footageFraming"],
                    visual=comparison,music=audio_comparison,minimumVisualDifferences=min((x["different"] for x in comparison),default=5))
        item=dict(title=plan["title"],episode=str(ep.resolve()),source=plan["source"],stage="verified",sha=sha,music_sha=music_sha,
                  direction=direction,score=score,visual=visual,audio=sound,report=report)
        put(db,key,"verified",time.time(),sha,item)
    save(report_path if report_path is not None else ep/"创作复核.json",report)
    return report



def require_delivery(video, revision_proof=None):
    sha = digest(video)
    with transaction() as db:
        row=db.execute("SELECT stage,data FROM works WHERE sha=? AND stage IN ('legacy','verified')",(sha,)).fetchone()
        if not row:
            if revision_proof is not None:
                old_sha = revision_proof["previous_film_sha256"]
                legacy = db.execute("SELECT 1 FROM works WHERE sha=? AND stage IN ('legacy','verified')", (old_sha,)).fetchone()
                if (legacy and revision_proof["film_sha256"] == sha
                        and Path(revision_proof["film"]).resolve() == Path(video).resolve()
                        and revision_proof.get("approved_audio_revision") is True):
                    return
            raise ValueError("这份科普成片尚无逐篇画面和配乐验收，请回原工程运行制片。")
        record=json.loads(row[1])
        if row[0]=="verified" and record["report"]["filmSHA256"]!=sha:
            raise ValueError("当前交付与科普验收指纹不符")
        if row[0] == "verified" and record["report"].get("animationEvidence"):
            episode = Path(record["episode"])
            sheet, path = episode / "每秒帧总览.jpg", episode / "导演成片复核.json"
            if not path.is_file() or not sheet.is_file():
                raise ValueError("请先看每秒帧总览并完成动画讲解复核")
            review = read(path)
            if (review.get("类型") != "动画讲解" or review.get("成片SHA256") != sha
                    or review.get("总览SHA256") != digest(sheet)):
                raise ValueError("导演成片复核与当前成片或总览不一致")

