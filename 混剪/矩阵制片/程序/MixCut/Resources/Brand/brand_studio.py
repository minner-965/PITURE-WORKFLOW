"""Work with the same brand, dictionary and review engine used for script approval."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from writing_model import open_writer
from compliance import LEVELS, local_check, review_many
from store import connect, dump, save_settings, settings, validate_rules


def sample(text, cfg, model=None, preview=None):
    if not text.strip():
        raise ValueError("请先输入要测试的文案")
    if preview is not None:
        validate_rules(preview["rules"])
        cfg = {**cfg, "rules": preview["rules"], "brand": preview["brand"]}
    if model is not None:
        return review_many(model, {"sample": text}, cfg)["sample"]
    hits = local_check(text, cfg["rules"], cfg)
    return {"level": max(["pass", *(hit["level"] for hit in hits)], key=LEVELS.index), "local": hits}


def main():
    request = json.loads(sys.stdin.readline())
    db = connect()
    model = None
    try:
        action = request["action"]
        if action == "settings":
            save_settings(db, request["settings"])
        cfg = settings(db)
        result = {"settings": cfg, "library": [], "ref": None}
        if action in ("local-test", "test"):
            if action == 'test':
                model = open_writer(cfg)
            result["review"] = sample(request["text"], cfg, model if action == "test" else None, request.get("preview"))
        elif action not in ("list", "settings"):
            raise ValueError("未知品牌操作")
        print(dump({"result": result}), flush=True)
    finally:
        if model is not None:
            model.close()
        db.close()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(dump({"error": str(exc)}), flush=True)
        sys.exit(1)
