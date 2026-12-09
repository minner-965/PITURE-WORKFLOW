"""Start one local incremental music audit per runtime root."""
from runtime_paths import path as runtime_path
import os,sys,subprocess,msvcrt
from pathlib import Path
from runtime_root import runtime_root

HERE=Path(__file__).resolve().parent
PYTHON=Path(str(runtime_path('studio_python')))
def start():
 env=os.environ.copy();env['PYTHONPATH']=str(runtime_path('workspace') / '万物荟/WWHP/tools/studio-packages')
 subprocess.Popen([str(PYTHON),str(HERE/'music_pipeline.py'),'--worker'],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))

def worker():
 root=runtime_root();lock=root/'music-audit.lock';lock.parent.mkdir(parents=True,exist_ok=True)
 with lock.open('a+b') as handle:
  try:msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
  except OSError:return
  env=os.environ.copy(); env['MIXCUT_DATA_ROOT']=str(root)
  subprocess.run([str(PYTHON),str(HERE/'music_torchaudio_separate.py')],env=env,check=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
  subprocess.run([str(PYTHON),str(HERE/'music_mood_full.py')],env=env,check=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
  subprocess.run([str(PYTHON),str(HERE/'music_audioset_analyze.py')],env=env,check=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
  env['MIXCUT_VOCAL_ONCE']='1'
  subprocess.run([str(PYTHON),str(HERE/'music_full_vocal_worker.py')],env=env,check=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
  subprocess.run([str(PYTHON),str(HERE/'music_audioset_merge.py')],env=env,check=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
  subprocess.run([str(PYTHON),str(HERE/'music_review_manifest.py')],env=env,check=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
if __name__=='__main__' and '--worker' in sys.argv:worker()
