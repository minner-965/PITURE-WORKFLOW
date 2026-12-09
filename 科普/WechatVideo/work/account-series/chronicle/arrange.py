"""Adapter for new scores; historical productions retain their original audio."""
from pathlib import Path
import json, shutil, sys

def create_score(work: Path,dest: Path,duration: float,style=None):
    dest=Path(dest); ep=dest.parent; planfile=ep/'plan.json'; timingfile=ep/'timing.json'
    if not planfile.exists() or not timingfile.exists():
        raise ValueError('旧工程需保留原配乐；新配乐必须提供 plan.json 和实际 timing.json')
    kit=Path(work).parent/'_kit'; sys.path.insert(0,str(kit))
    from science_score import compose
    result=compose(ep,json.loads(planfile.read_text('utf-8-sig')),json.loads(timingfile.read_text('utf-8-sig')))
    if dest.resolve() != (ep/'music.wav').resolve(): shutil.copyfile(result['path'],dest)
    return result
