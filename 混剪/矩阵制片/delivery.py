"""Collect finished factory and article videos for the two local matrix inputs."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
WWHP = ROOT / "万物荟/WWHP"
WECHAT = ROOT / "WechatVideo"
SERIES = WECHAT / "work/account-series/2025-2026"
OUTBOX = ROOT / "矩阵成片"
CHANNELS = {"factory": "01-工厂混剪", "article": "02-公众号科普"}
PROBE = Path(os.environ.get("MIXCUT_CONTENT_BIN", str(WWHP / "tools/MixCut/bin"))) / "ffprobe.exe"


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check_film(path, duration=None):
    result = subprocess.run(
        [str(PROBE), "-v", "error", "-show_entries", "stream=codec_type:format=duration",
         "-of", "json", str(path)], capture_output=True, check=True, encoding="utf-8",
    )
    data = json.loads(result.stdout)
    streams = {s["codec_type"] for s in data["streams"]}
    seconds = float(data["format"]["duration"])
    if not {"video", "audio"} <= streams or seconds <= 0:
        raise ValueError(f"成片缺少有效的音轨或画面：{path}")
    if duration is not None and abs(seconds - float(duration)) > 0.15:
        raise ValueError(f"时长与验收记录不符：{path}")


def write_publish_sidecar(target, video_sha, publish_text, channel, key, approval_id=None, approved_title=None):
    payload = {'schema': 1, 'video_sha256': video_sha, 'channel': channel,
               'source_id': key, 'approval_id': approval_id, 'publish_text': publish_text, 'approved_title': approved_title}
    sidecar = target.with_name(target.name + '.publish.json')
    with tempfile.NamedTemporaryFile(dir=target.parent, prefix='.publish-', suffix='.part', delete=False) as f:
        staged=Path(f.name)
    try:
        staged.write_text(json.dumps(payload,ensure_ascii=False,sort_keys=True,indent=2)+'\n',encoding='utf8')
        os.replace(staged,sidecar)
    finally:
        staged.unlink(missing_ok=True)
    return sidecar


def handoff(db, channel, key, source, name, *, expected_hash=None, size=None, duration=None, publish_text=None, approval_id=None, voice_proof=None, publish_script=None, approved_title=None, revision_proof=None):
    if channel == 'factory':
        content = HERE / 'content'
        if str(content) not in sys.path: sys.path.insert(0, str(content))
        from render import require_current_voice
        if not isinstance(voice_proof, dict):
            raise ValueError('工厂成片缺少当前音色凭据，需重做并从正式批次交付')
        require_current_voice(voice_proof)
    if not source.is_file() or source.suffix.lower() != ".mp4":
        raise ValueError(f"找不到正式 MP4：{source}")
    if size is not None and source.stat().st_size != size:
        raise ValueError(f"大小与验收记录不符：{source}")
    folder = OUTBOX / CHANNELS[channel]
    folder.mkdir(parents=True, exist_ok=True)
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name)
    sha = digest(source)
    if channel == 'factory' and voice_proof.get('sha256') != sha:
        raise ValueError('音色凭据未绑定该成片，需重做')
    if expected_hash is not None and sha != expected_hash:
        raise ValueError(f"内容与验收记录不符：{source}")
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT name, sha FROM films WHERE channel=? AND id=?", (channel, key)).fetchone()
        target = folder / name if row is None or row[1] != sha else folder / row[0]
        if row and row[1] != sha and os.path.normcase(row[0]) == os.path.normcase(name):
            raise ValueError('重做通过的成片需要新文件名，例如在文件名末尾加版本说明')
        if row and row[1] != sha and db.execute(
                "SELECT 1 FROM revisions WHERE channel=? AND id=? AND sha=?", (channel, key, sha)).fetchone():
            return 0  # An older production copy can still contain a previously delivered revision.
        if row and row[1] == sha and not target.exists():
            return 0  # A downstream operator may already have taken the film.
        present = digest(target) if target.is_file() else None
        if row and row[1] == sha and present == sha:
            if publish_text is not None:
                write_publish_sidecar(target, sha, publish_text, channel, key, approval_id, approved_title)
            return 0
        owner = db.execute("SELECT id FROM films WHERE channel=? AND name=?", (channel, target.name)).fetchone()
        if owner and owner[0] != key:
            raise ValueError(f"同名文件已用于另一条成片：{target}")
        if present and present != sha and (not row or present != row[1]):
            raise ValueError(f"同名文件内容有变化，请核对：{target}")
        if channel == "article":
            sys.path.insert(0,str(WECHAT/"_kit"))
            from science_history import require_delivery
            require_delivery(source, revision_proof=revision_proof)
        check_film(source, duration)
        if publish_script is not None:
            content = HERE / 'content'
            if str(content) not in sys.path:
                sys.path.insert(0, str(content))
            from store import atomic
            atomic(target.with_suffix('.口播稿.md'), publish_script)
        if publish_text is not None or approval_id is not None or publish_script is not None:
            write_publish_sidecar(target, sha, publish_text, channel, key, approval_id, approved_title)
        if present != sha:
            with tempfile.NamedTemporaryFile(dir=folder, prefix=".handoff-", suffix=".part", delete=False) as f:
                staged = Path(f.name)
            try:
                shutil.copyfile(source, staged)
                if digest(staged) != sha:
                    raise ValueError(f"原片在交付期间发生变化：{source}")
                if present is None:
                    staged.rename(target)  # Windows rejects an unexpected new destination.
                else:
                    os.replace(staged, target)
            finally:
                staged.unlink(missing_ok=True)
        db.execute("INSERT INTO films(channel,id,name,sha) VALUES(?,?,?,?) "
                   "ON CONFLICT(channel,id) DO UPDATE SET name=excluded.name,sha=excluded.sha",
                   (channel, key, target.name, sha))
        db.execute("INSERT OR IGNORE INTO revisions VALUES(?,?,?)", (channel, key, sha))
    print(f"{CHANNELS[channel]}  {target.name}")
    return 1


def factory_films(db, codes, project=None):
    # The release catalogue is ordered by preferred cut (including the approved 08 layout).
    catalogue = {}
    for row in read(WWHP / "records/releases.json"):
        catalogue.setdefault(row["code"], row)
    base = project or WWHP / "run/factory"
    work = base / "work/wanwuhui_1125"
    output = (base / "outputs").resolve()
    receipts = {p.parent.name: read(p) for p in (work / "new").glob("*/delivery.json")
                if p.parent.name.isdigit()}
    choices = sorted(set(codes) if codes else catalogue.keys() | receipts.keys(), key=int)
    count = 0
    for code in choices:
        release = catalogue.get(code)
        proof = receipts.get(code, {})
        if release:
            relative = Path(release["path"])
            source = WWHP / relative
            if relative.parts[:2] == ("factory", "outputs"):
                active = output / relative.relative_to("factory/outputs")
                if active.is_file():
                    source = active
            # A newly rendered cut is allowed to supersede the archive only with its own receipt.
            expected = release["sha256"]
        else:
            if not proof:
                raise ValueError(f"第 {code} 条没有正式验收记录")
            source = Path(proof["file"])
            if not source.resolve().is_relative_to(output):
                raise ValueError(f"正式成片路径不在本项目的输出目录：{source}")
            expected = None
        if proof and Path(proof["file"]).resolve() == source.resolve() and source.resolve().is_relative_to(output):
            count += handoff(db, "factory", code, source, source.name, size=proof["bytes"], duration=proof["seconds"])
        else:
            count += handoff(db, "factory", code, source, source.name, expected_hash=expected)
    return count


def article_films(db, selected=None):
    queue = read(SERIES / "公众号制作队列.json")
    count = 0
    matched = False
    for account, group in queue.items():
        for row in group["文章"]:
            if row.get("状态") != "已出片" or not row.get("成片"):
                continue
            code = ("white" if account == "跨境白皮书" else "inspection") + f"-{row['序号']:03}"
            if selected and selected != code:
                continue
            matched = True
            ep = SERIES / code
            proof, delivery = read(ep / "verified.json"), read(ep / "delivery.json")
            path = (WECHAT / "outputs/公众号系列/2025-2026" / account / row["成片"]).resolve()
            if (path.parent != (WECHAT / "outputs/公众号系列/2025-2026" / account).resolve()
                    or proof["video"] != path.name or Path(delivery["file"]).name != path.name
                    or delivery["source"] != row["原文"] or not path.with_suffix(".srt").is_file()):
                raise ValueError(f"公众号队列与成片验收记录不符：{code}")
            filename = f"{row['累计成片序号']:03}-{account}-{path.name}"
            count += handoff(db, "article", code, path, filename, size=proof["size"], duration=proof["duration"],
                             publish_script=(ep / "source-lines.txt").read_text("utf-8-sig"), approved_title=proof.get("title"))
    if selected and not matched:
        raise ValueError(f"第 {selected} 条尚无已出片记录")
    return count


def single_article(db, episode):
    proof, plan = read(episode / "验收.json"), read(episode / "plan.json")
    if (episode / "暂停交付").exists():
        raise ValueError("工程暂缓交付，先核实标记原因")
    if (episode / "修订中").exists() and os.environ.get("WW_ALLOW_REVISION_ID") != str(plan.get("articleId", "")):
        raise ValueError("工程标记修订中，暂停自动交付")
    for name, field in (("plan.json", "planSHA256"), ("成片.srt", "srtSHA256"), ("口播稿.md", "scriptSHA256")):
        if digest(episode / name) != proof[field]:
            raise ValueError(f"单篇验收记录与 {name} 不一致")
    # New custom renders may provide their true source-shot list; reserve before handoff.
    if (episode / "镜头清单.json").is_file() or (episode / "素材使用清单.json").is_file():
        sys.path.insert(0, str(WECHAT / "_kit"))
        from material_audit import inspect, commit
        commit(inspect(episode))
    key = "单篇/" + str(plan["account"]) + "/" + str(plan["articleId"])
    delivered = handoff(db, "article", key, episode / "成片.mp4", f"{plan['account']}-{plan['articleId']}-{proof['title']}.mp4",
                        expected_hash=proof["filmSHA256"], duration=proof["duration"],
                        publish_script=(episode / "口播稿.md").read_text("utf-8-sig"), approved_title=proof["title"])
    if (episode / "镜头清单.json").is_file() or (episode / "素材使用清单.json").is_file():
        commit(inspect(episode),final=True)
    return delivered


def article_revision(db, episode, accepted, name, copy):
    """Publish a reviewed audio revision under a new filename through the folder."""
    if Path(name).name != name or Path(name).suffix.lower() != '.mp4':
        raise ValueError('新版科普须用单独的 MP4 文件名')
    proof = read(accepted)
    verification, plan = read(episode/'verified.json'), read(episode/'plan.json')
    source = (episode/verification['video']).resolve()
    if source.parent != episode or source != Path(proof['film']).resolve():
        raise ValueError('新版成片与批准的试听路径不一致')
    old_sha = proof.get('previous_film_sha256') or proof.get('old_031_sha256')
    if not re.fullmatch(r'[0-9a-f]{64}', old_sha or ''):
        raise ValueError('缺少已通过旧片的 SHA')
    if (digest(source) != proof['film_sha256'] or source.stat().st_size != verification['size']
            or verification['voiceName'] != '真真'
            or digest(episode/'narration.wav') != proof['dry_sha256']
            or len((episode/'source-lines.txt').read_text('utf-8-sig').strip()) == 0):
        raise ValueError('新版字节、原始干声或验收记录不一致')
    gap = float(verification['mixEvidenceQC']['speaking_gap_db'])
    if not 4.5 <= gap <= 7.5:
        raise ValueError('新版人声和配乐差未通过')
    for field in ('plan.json','source-lines.txt'):
        if digest(episode/field) != digest(episode.parent/field):
            raise ValueError('重配版本修改了原审批正文或计划')
    source_text = (episode/'source-lines.txt').read_text('utf-8-sig')
    sys.path.insert(0,str(HERE/'content'))
    from store import connect, settings
    from publish_text import article_lines, validate
    _, narration_hash = article_lines(source_text)
    with connect() as content:
        approved_copy = validate(read(copy), settings(content), narration_hash)
    return handoff(db, 'article', str(plan.get('articleId') or episode.parent.name), source, name,
                   expected_hash=proof['film_sha256'], duration=verification['duration'],
                   publish_text=approved_copy, publish_script=source_text, approved_title=plan['title'],
                   revision_proof={**proof,'approved_audio_revision':True,'previous_film_sha256':old_sha})


def open_ledger(path):
    db = sqlite3.connect(path, timeout=60)
    with db:
        db.execute("CREATE TABLE IF NOT EXISTS films(channel TEXT, id TEXT, name TEXT COLLATE NOCASE, sha TEXT, "
                   "PRIMARY KEY(channel,id), UNIQUE(channel,name))")
        db.execute("CREATE TABLE IF NOT EXISTS revisions(channel TEXT, id TEXT, sha TEXT, PRIMARY KEY(channel,id,sha))")
        db.execute("INSERT OR IGNORE INTO revisions SELECT channel,id,sha FROM films")
    return db


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cmd = parser.add_subparsers(dest="action", required=True)
    factory = cmd.add_parser("factory")
    factory.add_argument("codes", nargs="*")
    factory.add_argument("--project", type=Path)
    single_factory = cmd.add_parser("factory-single")
    single_factory.add_argument("--file", type=Path, required=True)
    single_factory.add_argument("--manifest", type=Path, required=True)
    single_factory.add_argument("--sha256", required=True)
    single_factory.add_argument("--key", required=True)
    single_factory.add_argument("--name", required=True)
    single_factory.add_argument("--outbox", type=Path, required=True)
    article = cmd.add_parser("article")
    article.add_argument("episode", nargs="?")
    revision = cmd.add_parser("article-revision")
    revision.add_argument("episode", type=Path)
    revision.add_argument("--accepted", type=Path, required=True)
    revision.add_argument("--copy", type=Path, required=True)
    revision.add_argument("--name", required=True)
    cmd.add_parser("sync")
    cmd.add_parser("single").add_argument("episode", type=Path)
    args = parser.parse_args()
    db = open_ledger(HERE / "交付记录.sqlite3")
    try:
        count = 0
        if args.action in ("factory", "sync"):
            codes = [f"{int(c):02d}" for c in getattr(args, "codes", [])]
            count += factory_films(db, codes, getattr(args, "project", None))
        if args.action in ("article", "sync"):
            count += article_films(db, getattr(args, "episode", None))
        if args.action == "factory-single":
            proof=read(args.manifest.resolve(strict=True)); source=args.file.resolve(strict=True)
            if proof.get('sha256','').lower()!=args.sha256.lower() or digest(source)!=args.sha256.lower():
                raise ValueError('现场成片与验收 SHA 不一致')
            global OUTBOX
            destination = args.outbox.resolve(strict=True)
            if destination == (OUTBOX / CHANNELS['factory']).resolve():
                # Formal deliveries must bind the exact final bytes to a current approval and independent QC.
                sys.path.insert(0, str(HERE/'content'))
                import v2_batches
                from store import connect
                content_db = connect()
                try:
                    match = None
                    for record in content_db.execute('SELECT id,data FROM script_batches ORDER BY rowid DESC'):
                        batch = json.loads(record['data'])
                        for index, item in enumerate(batch.get('items', [])):
                            if (item.get('film') or {}).get('sha256') == args.sha256.lower():
                                match = (record['id'], index)
                                break
                        if match:
                            break
                    if not match:
                        raise ValueError('所选现场成片没有对应的正式审批批次与成片质检记录')
                    v2_batches.handoff(content_db, match[0], only_index=match[1], single_name=args.name)
                finally:
                    content_db.close()
                return
            previous_outbox, previous_channel = OUTBOX, CHANNELS['factory']
            try:
                OUTBOX=args.outbox.resolve(strict=True).parent; CHANNELS['factory']=args.outbox.name
                count += handoff(db,'factory',args.key,source,args.name,expected_hash=args.sha256)
            finally:
                OUTBOX=previous_outbox; CHANNELS['factory']=previous_channel
        if args.action == "article-revision":
            count += article_revision(db, args.episode.resolve(strict=True), args.accepted, args.name, args.copy)
        if args.action == "single":
            count += single_article(db, args.episode.resolve(strict=True))
        print(f"本次交付 {count} 条")
    finally:
        db.close()


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, sqlite3.Error, subprocess.CalledProcessError) as exc:
        print(f"成片交付失败：{exc}", file=sys.stderr)
        sys.exit(1)
