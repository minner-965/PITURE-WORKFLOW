"""Generate rule resources from the workspace skill and approved examples.

--check is read-only; --write refuses to overwrite a locally edited generated
file, using recorded hashes of the previous successful generation.
"""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STATE = ROOT / '矩阵制片/content/sync_generated.json'

def digest(data):
    return hashlib.sha256(data).hexdigest()

def same(current, desired):
    if current is None: return False
    return current.decode("utf-8-sig").replace("\r\n", "\n") == desired.decode("utf-8-sig").replace("\r\n", "\n")

def outputs(root=ROOT):
    skill = root / '.agents/skills/rewrite-wanwuhui-videos'
    wwh = root / '万物荟/WWHP'
    prompts = root / 'WHFactory/project/work/mixcut-windows-main/src/MixCut/Resources/Prompts'
    skill_text = (skill / 'SKILL.md').read_bytes()
    references = (skill / 'references/环节话术.md').read_bytes()
    examples = (wwh / 'run/文案修订/环节版示范五篇_20261201.md').read_bytes()
    return {
        wwh / '.agents/skills/rewrite-wanwuhui-videos/SKILL.md': skill_text,
        wwh / '.agents/skills/rewrite-wanwuhui-videos/references/环节话术.md': references,
        prompts / 'wanwuhui_script_skill.md': skill_text,
        prompts / 'wanwuhui_stage_scripts.md': references,
        prompts / 'wanwuhui_stage_examples.md': examples,
    }


def run(root=ROOT, write=False):
    state = root / '矩阵制片/content/sync_generated.json'
    known = json.loads(state.read_text(encoding='utf-8')) if state.exists() else {}
    desired = outputs(root)
    errors = []
    for path, data in desired.items():
        rel = path.relative_to(root).as_posix()
        current = path.read_bytes() if path.exists() else None
        if same(current, data): continue
        if not write:
            errors.append(f'生成资源不同步：{rel}')
        elif current is not None and digest(current) != known.get(rel):
            errors.append(f'生成资源被独立修改，拒绝覆盖：{rel}')
    if errors or not write: return errors
    for path, data in desired.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists() or not same(path.read_bytes(), data): path.write_bytes(data)
    state.write_text(json.dumps({p.relative_to(root).as_posix(): digest(p.read_bytes()) for p,data in desired.items()}, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    return []

def main():
    parser = argparse.ArgumentParser(); parser.add_argument('--write',action='store_true'); parser.add_argument('--root',type=Path,default=ROOT)
    args=parser.parse_args(); errors=run(args.root.resolve(),args.write)
    for error in errors: print(error)
    if not errors: print('文案资源同步' + ('完成' if args.write else '检查通过'))
    return bool(errors)
if __name__ == '__main__': raise SystemExit(main())
