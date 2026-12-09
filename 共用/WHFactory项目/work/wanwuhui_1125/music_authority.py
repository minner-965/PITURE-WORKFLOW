"""Read the shared factory speech-to-music balance, without a local fallback."""
import json
from pathlib import Path

def music_rules():
    for parent in Path(__file__).resolve().parents:
        authority = parent / "WHFactory/project/work/wanwuhui_1125/\u5236\u4f5c\u89c4\u5219.json"
        if authority.is_file():
            music = json.loads(authority.read_text(encoding="utf-8"))["music"]
            return music
    raise FileNotFoundError("Authoritative factory music rules unavailable")

def music_balance():
    rule = music_rules()
    return float(rule["speaking_margin_target_db"]), float(rule["speaking_margin_tolerance_db"])

def master_stems(stage, voice, music, talking, *, new_production=False):
    import importlib.util
    for parent in Path(__file__).resolve().parents:
        source = parent / "WHFactory/project/work/wanwuhui_1125/promo_balance.py"
        if source.is_file():
            spec = importlib.util.spec_from_file_location("_factory_authority_promo_balance", source)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            if new_production:
                import sys
                sys.path.insert(0, str(source.parent))
                from factory_effects import legacy_new_master
                return legacy_new_master(stage, voice, music, talking, music_rules(), module.master_stems)
            return module.master_stems(stage, voice, music, talking, music_rules())
    raise FileNotFoundError("Authoritative factory mastering implementation unavailable")
