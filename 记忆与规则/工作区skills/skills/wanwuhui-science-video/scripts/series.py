"""Portable SQLite checkpoint for one local series. Run with --help."""
import argparse
from datetime import date, datetime, timezone
import json
from pathlib import Path, PurePosixPath
import sqlite3
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from common import digest, read, write


def public_url(url):
    if not url:
        return ""
    u = urlsplit(url)
    if u.scheme not in ("https", "http") or not u.netloc or u.username or u.password:
        raise ValueError("需要可公开访问的出处链接")
    query = parse_qsl(u.query)
    if u.hostname == "mp.weixin.qq.com":
        query = [(k, v) for k, v in query if k in ("__biz", "mid", "idx", "sn")]
    return urlunsplit((u.scheme, u.netloc, u.path, urlencode(sorted(query)), ""))


def stable_asset(value):
    path = PurePosixPath(str(value).replace("\\", "/"))
    if path.is_absolute() or ".." in path.parts or (path.parts and ":" in path.parts[0]):
        raise ValueError("媒体台账使用相对共享库的路径")
    return "/".join("万物荟工厂" if p == "万物荟素材库" else p for p in path.parts).casefold()


def connection(db):
    db.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db, timeout=20)
    con.row_factory = sqlite3.Row
    con.executescript("""
    CREATE TABLE IF NOT EXISTS articles(
      id TEXT PRIMARY KEY, account TEXT NOT NULL, seq INTEGER NOT NULL, day TEXT NOT NULL, clock TEXT NOT NULL,
      title TEXT NOT NULL, url TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'pending',
      number INTEGER UNIQUE, form TEXT NOT NULL DEFAULT '', proof TEXT NOT NULL DEFAULT '', reason TEXT NOT NULL DEFAULT '');
    CREATE UNIQUE INDEX IF NOT EXISTS article_urls ON articles(url) WHERE url<>'';
    CREATE TABLE IF NOT EXISTS assets(article TEXT NOT NULL, kind TEXT NOT NULL, value TEXT NOT NULL, UNIQUE(kind,value));
    """)
    return con


def next_article(con):
    rows = list(con.execute("SELECT * FROM articles WHERE state='pending' ORDER BY day,clock,account,seq,id"))
    if not rows:
        return None, ""
    same = [r for r in rows if r["day"] == rows[0]["day"]]
    if any(not r["clock"] for r in same):
        if len({r["account"] for r in same}) > 1:
            return None, "同日跨账号发布顺序待核：" + "、".join(r["id"] for r in same if not r["clock"])
        same.sort(key=lambda r: (r["seq"], r["id"]))
    return same[0], ""


def import_snapshot(con, snapshot):
    for r in snapshot["articles"]:
        date.fromisoformat(r["day"])
        if r.get("clock"):
            datetime.strptime(r["clock"], "%H:%M")
        url = public_url(r.get("url"))
        state = r.get("state", "pending")
        if state not in ("done", "paid", "pending") or (r.get("number") is not None and (state!="done" or not isinstance(r["number"],int) or r["number"]<1)):
            raise ValueError(f"无效文章状态 {r['id']}")
        known = con.execute("SELECT * FROM articles WHERE id=? OR (url<>'' AND url=?)", (r["id"],url)).fetchone()
        if known:
            if known["id"]!=r["id"] or known["account"]!=r["account"] or known["seq"]!=r["seq"] or (known["url"] and url and known["url"]!=url):
                raise ValueError("索引身份冲突 "+r["id"])
            if known["state"]!="pending" and state!="pending" and (known["state"]!=state or known["number"]!=r.get("number")):
                raise ValueError("两个断点记录冲突 "+r["id"])
            con.execute("UPDATE articles SET clock=coalesce(nullif(?,''),clock),url=coalesce(nullif(?,''),url) WHERE id=?",
                        (r.get("clock",""),url,known["id"]))
            if known["state"]=="pending" and state!="pending":
                con.execute("UPDATE articles SET state=?,number=?,form=?,proof=?,reason=? WHERE id=?",
                            (state,r.get("number"),r.get("form",""),r.get("proof",""),r.get("reason",""),r["id"]))
        else:
            con.execute("INSERT INTO articles VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                        (r["id"],r["account"],r["seq"],r["day"],r.get("clock",""),r["title"],url,state,
                         r.get("number"),r.get("form",""),r.get("proof",""),r.get("reason","")))
    for a in snapshot.get("assets", []):
        value=stable_asset(a["value"]) if a["kind"]=="library" else a["value"]
        owner=con.execute("SELECT article FROM assets WHERE kind=? AND value=?",(a["kind"],value)).fetchone()
        if owner and owner[0]!=a["article"]:
            raise ValueError("两个制片项目使用了同一素材："+value)
        con.execute("INSERT OR IGNORE INTO assets VALUES(?,?,?)",(a["article"],a["kind"],value))


def need_current(con, aid):
    row, why = next_article(con)
    if not row or row["id"]!=aid:
        raise ValueError(why or "待处理的最早文章是 "+(row["id"] if row else "无"))
    return row


def number(con):
    last,total=con.execute("SELECT coalesce(max(number),0),count(*) FROM articles WHERE state='done'").fetchone()
    return max(last,total)+1


def commit(con, ep):
    p=read(ep/"plan.json")
    receipt=read(ep/"验收.json")
    if (receipt["filmSHA256"]!=digest(ep/"成片.mp4") or receipt["srtSHA256"]!=digest(ep/"成片.srt") or
        receipt["planSHA256"]!=digest(ep/"plan.json") or receipt["scriptSHA256"]!=digest(ep/"口播稿.md")):
        raise ValueError("成片、字幕、文案或脚本与验收版本不一致")
    old=con.execute("SELECT * FROM articles WHERE id=?",(p["articleId"],)).fetchone()
    if old and old["state"]=="done" and old["proof"]==receipt["filmSHA256"]:
        return old["number"]
    row=need_current(con,p["articleId"])
    if not row["url"] or public_url(p["source"])!=row["url"]:
        raise ValueError("请先核对并登记这条发布记录的公开出处")
    if not p.get("treatment","").strip():
        raise ValueError("请记录成片实际使用的叙事方式 treatment")
    prev=con.execute("SELECT form FROM articles WHERE state='done' ORDER BY number DESC LIMIT 1").fetchone()
    if prev and prev[0] and prev[0]==p["treatment"]:
        raise ValueError("相邻两条讲法相同，请按文章内容换叙事方式或镜头结构")
    seen=set()
    for a in [*receipt.get("usedAssets",[]),*p.get("usedAssets",[])]:
        kind=a["kind"]; val=stable_asset(a["value"]) if kind=="library" else a["value"]
        key=(kind,val)
        if key in seen: continue
        seen.add(key)
        if con.execute("SELECT 1 FROM assets WHERE kind=? AND value=?",key).fetchone():
            raise ValueError("素材已经用于其他成片："+val)
        con.execute("INSERT INTO assets VALUES(?,?,?)",(row["id"],kind,val))
    n=number(con)
    con.execute("UPDATE articles SET state='done',number=?,form=?,proof=? WHERE id=?",(n,p["treatment"],receipt["filmSHA256"],row["id"]))
    return n


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db",type=Path,default=Path("制片断点.sqlite"))
    sub=parser.add_subparsers(dest="cmd",required=True)
    for cmd in ("import","export"):
        sub.add_parser(cmd).add_argument("file",type=Path)
    for cmd in ("next","status"):sub.add_parser(cmd)
    edit=sub.add_parser("bind");edit.add_argument("id");edit.add_argument("--url");edit.add_argument("--time")
    paid=sub.add_parser("paid");paid.add_argument("id");paid.add_argument("--reason",required=True)
    done=sub.add_parser("done");done.add_argument("episode",type=Path)
    find=sub.add_parser("asset");find.add_argument("path")
    args=parser.parse_args()
    con=connection(args.db)
    try:
        with con:
            con.execute("BEGIN IMMEDIATE" if args.cmd in ("import","bind","paid","done") else "BEGIN")
            if args.cmd=="import":
                import_snapshot(con, read(args.file));print("索引已合并")
            elif args.cmd=="export":
                write(args.file,dict(version=1,exportedAt=datetime.now(timezone.utc).isoformat(),
                      articles=[dict(r) for r in con.execute("SELECT * FROM articles ORDER BY day,clock,seq")],
                      assets=[dict(r) for r in con.execute("SELECT * FROM assets")]))
            elif args.cmd=="next":
                row,why=next_article(con)
                print(json.dumps({"article":dict(row) if row else None,"nextNumber":number(con),"notice":why},ensure_ascii=False))
            elif args.cmd=="status":
                print(dict(con.execute("SELECT state,count(*) FROM articles GROUP BY state")))
            elif args.cmd=="asset":
                row=con.execute("SELECT article FROM assets WHERE kind='library' AND value=?",(stable_asset(args.path),)).fetchone()
                print(row["article"] if row else "未登记")
            elif args.cmd=="bind":
                if not args.url and not args.time:raise ValueError("填写 --url 或 --time")
                if args.time:datetime.strptime(args.time,"%H:%M")
                locked=con.execute("SELECT state,url,clock FROM articles WHERE id=?",(args.id,)).fetchone()
                if not locked:raise ValueError("未知文章")
                if locked["state"]!="pending" and ((args.url and public_url(args.url)!=locked["url"]) or (args.time and args.time!=locked["clock"])):
                    raise ValueError("已确认条目的身份或发布时间不能通过补录操作更改")
                con.execute("UPDATE articles SET url=coalesce(nullif(?,''),url),clock=coalesce(?,clock) WHERE id=?",
                            (public_url(args.url),args.time,args.id))
            elif args.cmd=="paid":
                existing=con.execute("SELECT state FROM articles WHERE id=?",(args.id,)).fetchone()
                if not existing or existing[0]!="paid":
                    need_current(con,args.id)
                    if not args.reason.strip():raise ValueError("请填写页面明确显示的付费提示")
                    con.execute("UPDATE articles SET state='paid',reason=? WHERE id=?",(args.reason,args.id))
            else:
                print(f"已确认总第 {commit(con,args.episode.resolve()):03} 条")
    finally:
        con.close()


if __name__=="__main__":
    main()
