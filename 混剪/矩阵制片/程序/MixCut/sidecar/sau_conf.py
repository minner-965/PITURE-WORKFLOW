"""Per-user configuration loaded as conf.py by social-auto-upload."""
import os
from pathlib import Path

BASE_DIR = Path(os.environ["MIXCUT_SIDECAR_STATE"])
XHS_SERVER = "http://127.0.0.1:11901"
LOCAL_CHROME_PATH = ""
LOCAL_CHROME_HEADLESS = True
DEBUG_MODE = False
YT_PROXY = None
