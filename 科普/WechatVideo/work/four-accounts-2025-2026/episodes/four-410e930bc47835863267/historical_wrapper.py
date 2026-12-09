import sys,runpy
from pathlib import Path
s=Path(r'F:\codex\.agents\skills\wanwuhui-science-video\scripts');sys.path.insert(0,str(s));import common
old=common.load_plan
common.load_plan=lambda ep,production=False:old(ep,production=False)
script=s/sys.argv[1];sys.argv=[str(script),*sys.argv[2:]];runpy.run_path(str(script),run_name='__main__')
