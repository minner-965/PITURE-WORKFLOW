"""Run VoiceStudio's MOSS sidecar with the compatibility guard for its pinned Transformers 4."""
from importlib.metadata import version
import importlib.util
import os
from pathlib import Path
import sys

entry=Path(os.environ['LOCALAPPDATA'])/'Programs/VoiceStudio/resources/backend/engines/moss_tts_nano_subprocess/main.py'
spec=importlib.util.spec_from_file_location('voicestudio_moss_sidecar',entry)
studio=importlib.util.module_from_spec(spec)
spec.loader.exec_module(studio)
if int(version('transformers').split('.')[0])==4:
    # The Studio 0.5.8 patch turns lists into sets for Transformers 5.
    # Transformers 4 concatenates these lists with its own additional patterns.
    studio._accept_list_ignore_patterns=lambda: None
sys.exit(studio.main())
