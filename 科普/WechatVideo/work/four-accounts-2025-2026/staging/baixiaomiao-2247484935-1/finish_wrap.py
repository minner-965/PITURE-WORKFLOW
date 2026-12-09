import sys,re
from pathlib import Path
w=Path(r'F:\codex\WechatVideo');sys.path.insert(0,str(w/'_kit'));from setup_workspace import env
import os
os.environ.update(env());os.environ['WW_MEDIA_ROOT']=str(w/'_kit/materials')
s=Path(r'F:\codex\.agents\skills\wanwuhui-science-video\scripts');sys.path.insert(0,str(s));import finish
def caption(line):
 line=line.replace('\\','＼').replace('{','｛').replace('}','｝'); rows=[]
 while len(line)>16:
  poss=[m.end() for m in re.finditer(r'[，。；！？、]',line[:16]) if m.end()>=8]; cut=poss[-1] if poss else 16; rows.append(line[:cut]);line=line[cut:]
 if line:rows.append(line)
 return r'\N'.join(rows)
finish.caption=caption
finish.finish(Path(__file__).parent)
