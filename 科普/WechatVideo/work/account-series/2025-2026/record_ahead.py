"""Prepare the next article's selected narration while the current film renders."""
import subprocess
import sys
import time
import ctypes
from material import read,scope,archive,article_material,produced
from run_batch import env,other_voice,video_dir,voice_ready
from voice_profile import episode_studio,settings
import brand_editor

def memory_available():
    class Status(ctypes.Structure):
        _fields_=[('length',ctypes.c_ulong),('load',ctypes.c_ulong),('total',ctypes.c_ulonglong),
                  ('available',ctypes.c_ulonglong),('other',ctypes.c_ulonglong*5)]
    stat=Status();stat.length=ctypes.sizeof(stat)
    return ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)) and stat.available>=4*1024**3

def main():
    batch=read(scope/'制片批次.json')
    for source in batch['plannedSources']:
        while True:
            active=read(scope/'制片批次.json')
            if active['status']!='running' or active['plannedSources']!=batch['plannedSources']:return
            q=read(scope/'公众号制作队列.json')
            origin=next(((account,r) for account,v in q.items() for r in v['文章'] if r.get('原文')==source),None)
            if not origin:break
            account,row=origin
            ep=video_dir(account,row)
            if produced(row) or row['状态']=='付费跳过' or voice_ready(ep):break
            if not row.get('内容原文') or not (ep/'plan.json').is_file() or not (ep/'source-lines.txt').is_file():
                time.sleep(8);continue
            plan=read(ep/'plan.json')
            if plan.get('source')!=source or article_material(read(archive/row['归档']))['preview']:break
            if brand_editor.applies(account,row) and plan.get('editorialBrief',{}).get('version')!=brand_editor.VERSION:
                time.sleep(8);continue
            if not memory_available() or (ep/'改稿要求.json').exists() or any(other_voice(g.parent) for g in scope.glob('*/voice.lock')):
                time.sleep(5);continue
            episode_studio(ep)
            if settings().get('state')!='ready':
                time.sleep(10);continue
            with (ep/'voicestudio-batch.log').open('ab') as log:
                p=subprocess.run([sys.executable,'-u',str(scope/'voicestudio_batch.py'),str(ep)],cwd=scope,env=env,
                                 stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
            if p.returncode:
                # The ordering worker owns editorial corrections and retry scheduling.
                print(ep.name,'voice attempt returned',p.returncode,flush=True)
                break
            break
if __name__=='__main__':main()
