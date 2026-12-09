"""原工程的 SenseVoice 时点接口。只重算缺失或音频已更新的识别结果。"""
import subprocess,sys
from pathlib import Path
from where import KIT, PY, environment
def asr_many(paths):
    pending=[p for p in map(Path,paths) if not p.with_suffix('.asr.json').exists() or p.with_suffix('.asr.json').stat().st_mtime_ns<p.stat().st_mtime_ns]
    if pending:
        subprocess.run([str(PY),'-X','utf8',str(KIT/'scripts/asr_job.py'),*map(str,pending)],env=environment(),check=True)
