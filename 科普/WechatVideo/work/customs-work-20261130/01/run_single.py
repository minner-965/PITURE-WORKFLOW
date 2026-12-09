from pathlib import Path
import subprocess,sys
p=Path(__file__).resolve().parent
subprocess.run([sys.executable,str(p/'rebuild_audio.py')],check=True)
subprocess.run([sys.executable,str(p/'refresh_preview.py')],check=True)
subprocess.run([sys.executable,str(p/'recut.py')],check=True)
