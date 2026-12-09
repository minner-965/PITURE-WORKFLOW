"""Read the portable folder layout, also when imported by legacy scripts."""
import os
from pathlib import Path

BUNDLE = Path(os.environ.get('WANWUHUI_BUNDLE', Path(__file__).resolve().parents[4]))
