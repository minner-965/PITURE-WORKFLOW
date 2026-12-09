"""Run MixCut's stage-07 link download (downloads.fetch) without the UI host.
Template extraction needs the MixCut host for media/AI replies, so it is skipped (analyze=None)."""
import json, sys
sys.path.insert(0, r"F:\codex\矩阵制片\content")
sys.stdout.reconfigure(encoding="utf-8")
from store import connect, settings, load_ref, DATA
from downloads import fetch

text = sys.argv[1]
db = connect()
try:
    results = fetch(db, text, settings(db), None)
    print(json.dumps({"data": str(DATA), "results": results}, ensure_ascii=False, indent=1))
    for r in results:
        if r.get("id"):
            ref = load_ref(db, r["id"])
            print(json.dumps({k: ref.get(k) for k in ("id", "title", "file", "duration", "meta")}, ensure_ascii=False, indent=1, default=str))
finally:
    db.close()
