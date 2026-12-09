from pathlib import Path
import sys
ep=Path(__file__).resolve().parent
sys.path.insert(0,str(ep.parent))
from automatic import build
build(ep)
