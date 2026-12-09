"""Synthetic scheduling state for the disconnected Windows Sandbox UI smoke only."""
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import uuid

if os.environ.get("USERNAME", "").lower() != "wdagutilityaccount":
    raise SystemExit("Requires the disposable Windows Sandbox user")
workspace = Path(os.environ["MIXCUT_MATRIX_WORKSPACE"])
second = os.environ.get("MIXCUT_QA_SECOND_PLATFORM", "xiaohongshu")
assert second in ("xiaohongshu", "channels")
mix = workspace / "矩阵成片" / "01-工厂混剪"
article = workspace / "矩阵成片" / "02-公众号科普"
if sys.argv[1] == "prepare-inbox":
    mix.mkdir(parents=True)
    article.mkdir(parents=True)
    for n in (16, 17, 18):
        (workspace.parent / f"{n}.mp4").rename(workspace / f"{n}.mp4")
    shutil.copyfile(workspace / "16.mp4", mix / "历史存档.mp4")
    print("{}")
    sys.exit(0)
if sys.argv[1] == "deliver-inbox":
    shutil.copyfile(workspace / "17.mp4", mix / "02-新混剪.mp4")
    target = article / "033-系列-025-2025-03-14-新科普.mp4"
    shutil.copyfile(workspace / "18.mp4", target)
    ledger = workspace / "矩阵制片" / "交付记录.sqlite3"
    ledger.parent.mkdir()
    with sqlite3.connect(ledger) as delivery:
        delivery.execute("CREATE TABLE films(channel TEXT,id TEXT,name TEXT,sha TEXT)")
        delivery.execute("INSERT INTO films VALUES ('article','test-025',?,?)",
                         (target.name, hashlib.sha256(target.read_bytes()).hexdigest()))
    print("{}")
    sys.exit(0)
db = Path(os.environ["APPDATA"]) / "MixCut" / "mixcut.db"
if not db.is_file():
    raise SystemExit("Guest MixCut database is missing")
with sqlite3.connect(db, timeout=10) as conn:
    if sys.argv[1] == "block-draft":
        task, title = conn.execute("SELECT Id,Title FROM PublishTasks WHERE Platform='douyin' AND Status='draft' ORDER BY Id LIMIT 1").fetchone()
        (workspace / "blocked-draft.json").write_text(json.dumps([task, title]), "utf-8")
        conn.execute("UPDATE PublishTasks SET Title=? WHERE Id=? AND Status='draft'", ("行业第一", task))
    if sys.argv[1] == "restore-draft":
        task, title = json.loads((workspace / "blocked-draft.json").read_text("utf-8"))
        assert conn.execute("SELECT COUNT(*) FROM PublishTasks WHERE Status='draft' AND ConfirmedAt IS NULL").fetchone()[0] == 30
        assert conn.execute("UPDATE PublishTasks SET Title=? WHERE Id=? AND Status='draft' AND Title=?", (title,task,"行业第一")).rowcount == 1
    if sys.argv[1] == "seed":
        # State fixtures exist only inside the guest. They have no platform sessions.
        if conn.execute("SELECT count(*) FROM PublishAccounts").fetchone()[0] != 1:
            raise SystemExit("Expected only the account created by this UI smoke")
        conn.execute("UPDATE PublishPreferences SET LastDailyCheck=?", (dt.date.today().isoformat(),))
        for platform in ("douyin", second):
            for i in range(8):
                conn.execute("""INSERT INTO PublishAccounts
                  (Id,Platform,Name,Stage,"Group",Note,Paused,LoginStatus,LastLoginAt,ConsecutiveFailures)
                  VALUES (?,?,?,'new','sandbox','synthetic',0,'ok',?,0)""",
                  (str(uuid.uuid4()).upper(), platform, f"Sandbox-{platform}-{i+1}", dt.datetime.now().isoformat(" ")))
    if sys.argv[1] == "make-one-due":
        # Advance one confirmed fixture's due time, without changing the guest clock.
        assert conn.execute("SELECT count(*) FROM PublishTasks WHERE Status='confirmed'").fetchone()[0] == 30
        task_id = conn.execute("SELECT Id FROM PublishTasks WHERE Platform='douyin' ORDER BY ScheduledAt,Id LIMIT 1").fetchone()[0]
        due = dt.datetime.now() - dt.timedelta(minutes=1)
        conn.execute("UPDATE PublishTasks SET ScheduledAt=? WHERE Id=?", (due.isoformat(" "), task_id))

    def count(sql):
        return conn.execute(sql).fetchone()[0]
    totals = dict(conn.execute("SELECT Status,count(*) FROM PublishTasks GROUP BY Status"))
    report = {"accounts": count("SELECT count(*) FROM PublishAccounts"),
              "realUnsignedCheck": bool(count("SELECT count(*) FROM PublishAccounts WHERE Name='Sandbox-Login' AND LastCheckedAt IS NOT NULL AND LoginStatus='never'")),
              "drafts": totals.get("draft", 0), "confirmed": totals.get("confirmed", 0), "failed": totals.get("failed", 0),
              "planned": count("SELECT count(*) FROM PublishTasks WHERE ScheduledAt IS NOT NULL AND AccountId IS NOT NULL"),
              "runnerStarted": count("SELECT count(*) FROM PublishTasks WHERE StartedAt IS NOT NULL"),
              "perPlatform": dict(conn.execute("SELECT Platform,count(*) FROM PublishTasks GROUP BY Platform"))}
    if sys.argv[1] == "audit":
        assert report["realUnsignedCheck"] and report["confirmed"] == report["planned"] == 30
        assert report["perPlatform"] == {"douyin": 15, second: 15} and not report["runnerStarted"]
        distinct_inputs = count("SELECT count(DISTINCT VideoSha256) FROM PublishTasks")
        assert distinct_inputs == 15
        by_account = {}
        for account, stamp in conn.execute("SELECT AccountId,ScheduledAt FROM PublishTasks ORDER BY ScheduledAt"):
            by_account.setdefault(account, []).append(dt.datetime.fromisoformat(stamp))
        for dates in by_account.values():
            assert len({t.date() for t in dates}) == len(dates)
            assert all((b-a).total_seconds() >= 10800 for a,b in zip(dates,dates[1:]))
            assert all((b.date()-a.date()).days >= 7 for a,b in zip(dates,dates[2:]))
        report.update(windows=os.environ["COMPUTERNAME"], validMp4Inputs=distinct_inputs, simulatedSignedInAccounts=16,
                      verifiedQuotaGapAndBatch=True, publishedToPlatforms=False, timestamp=dt.datetime.now(dt.timezone.utc).isoformat())
    report["autoScheduled"] = count("SELECT count(*) FROM PublishTasks WHERE AutoImported=1 AND ScheduledAt IS NOT NULL")
    if sys.argv[1] == "audit-inbox":
        rows = conn.execute("SELECT Title,Platform,Status,AccountId,ScheduledAt,ConfirmedAt,StartedAt FROM PublishTasks WHERE AutoImported=1").fetchall()
        expected = {(title,p) for title in ("新科普","新混剪") for p in ("douyin",second)}
        assert {(row[0],row[1]) for row in rows} == expected and len(rows) == 4
        assert all(row[2] == "draft" and row[3] and row[4] and row[5] is None and row[6] is None for row in rows)
        assert count("SELECT count(*) FROM PublishTasks WHERE Title='历史存档'") == 0
        report = {"newFiles":2, "scheduledDrafts":4, "platforms":["douyin",second], "confirmed":0,
                  "submissions":0, "archivedFilesImported":0, "uiActionsForFolderIntake":0}
    if sys.argv[1] == "verify-runner":
        assert report["runnerStarted"] == report["failed"] == 1 and report["confirmed"] == 29
        status, reason, sent_at, login = conn.execute("""
            SELECT t.Status,t.Error,t.PublishedAt,a.LoginStatus FROM PublishTasks t
            JOIN PublishAccounts a ON a.Id=t.AccountId WHERE t.StartedAt IS NOT NULL""").fetchone()
        assert status == "failed" and reason == "需要扫码" and sent_at is None and login == "expired"
        report = {"fixtureDueTimeAdvanced": True, "started": 1, "status": status, "reason": reason,
                  "remainingConfirmed": 29, "realPlatformSubmissions": 0}
    print(json.dumps(report))
