"""Operator commands for a restored WeChat series workspace."""
import argparse
from collections import Counter
from datetime import datetime
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys

from setup_workspace import KIT,ROOT,SCOPE,read,save,env,next_candidate

def status():
    queue=read(SCOPE/'公众号制作队列.json');voice=read(SCOPE/'旁白方案.json')
    total_done=0
    for account,b in queue.items():
        state=Counter(r['状态'] for r in b['文章'])
        total_done+=sum(bool(r.get('成片')) or r['状态']=='初版已清理' for r in b['文章'])
        print(account,b['记录数'],'篇',dict(state))
    print('系列已完成',total_done,'条。下一篇',next_candidate(queue))
    print('本批',read(SCOPE/'制片批次.json')['status'])
    from voice_profile import selected_voice
    print('配音',selected_voice(),voice['provider'],'语速以音色登记为准')
    print('素材',read(SCOPE/'制作规则.json')['素材']['共享目录'])

def begin_batch(count):
    import run_batch as batch
    if count<1:raise ValueError('批量条数应为正整数')
    with batch.exclusive(SCOPE/'production.lock'):
        batch.refresh()
        path=SCOPE/'制片批次.json'
        previous=read(path) if path.exists() else {}
        if previous.get('status')=='complete' or not previous:
            q=read(batch.queue)
            base=[r['原文'] for b in q.values() for r in b['文章'] if batch.produced(r)]
            voice=read(SCOPE/'旁白方案.json')
            data=dict(requested=count,startingPublished=len(base),previouslyPublished=base,status='active',
                      started=datetime.now().astimezone().isoformat(timespec='seconds'),published=[],
                      voiceSetting='MixCut.settings.voices',voiceRegistry='万物荟/WWHP/voices/音色登记.json')
            save(path,data)
        else: print('接续未完成批次',previous.get('requested'),'条',flush=True)
    subprocess.run([str(KIT/'runtime/python/python.exe'),'-u',str(SCOPE/'run_batch.py')],env=env(),cwd=ROOT,check=True)
    bridge = read(SCOPE/'制作规则.json').get('矩阵交付', {}).get('入口')
    if bridge and (ROOT/bridge).is_file():
        subprocess.run([sys.executable, '-B', '-X', 'utf8', str(ROOT/bridge), 'article'], check=True)

def memories():
    mem=Path(os.environ.get('CODEX_HOME',str(Path.home()/'.codex')))/'memories_v2/extensions/ad_hoc/notes'
    mem.mkdir(parents=True,exist_ok=True)
    for source in sorted((KIT/'context/memory/notes').glob('*.md')):
        dst=mem/source.name;data=source.read_bytes()
        if dst.exists() and dst.read_bytes()!=data:
            dst=mem/(source.stem+'-wechat-import-'+hashlib.sha256(data).hexdigest()[:8]+'.md')
        if not dst.exists():dst.write_bytes(data)
    key=hashlib.sha256(str(ROOT).lower().encode()).hexdigest()[:8]
    target=mem/('2026-11-27-wechat-workspace-'+key+'.md')
    if not target.exists():
        target.write_text(f'# 公众号视频工作区\n\n本机工作区为 {ROOT}。接续时先读根目录 AGENTS.md、新电脑使用手册.md 和 work/account-series/2025-2026/制作规则.json。总集数以两号队列及实物验收为准。后续配音读取 MixCut.settings.voices 和工厂音色登记，以 CosyVoice CLI 生成。较早的配音笔记是旧集历史。\n','utf8')
    print('项目记忆已写入',mem)

def choose_materials(folder):
    path=Path(folder).resolve()
    if not path.is_dir():raise FileNotFoundError(path)
    rules=read(SCOPE/'制作规则.json')
    rules['素材']['共享目录']=str(path);save(SCOPE/'制作规则.json',rules)
    machine=read(KIT/'machine.json');machine['materials']=str(path);save(KIT/'machine.json',machine)
    import material
    material.series_rules['素材']['共享目录']=str(path)
    import studio_assets
    studio_assets.library=path
    studio_assets.contact()
    print('当前可用图像与视频',len(studio_assets.scan()),'项',path)

def voice_ui():
    raise RuntimeError('公众号科普配音已切换到工厂共享音色登记和 CosyVoice CLI；旧 VoiceStudio 角色界面不再用于生产。')

def main():
    parser=argparse.ArgumentParser()
    sub=parser.add_subparsers(dest='action')
    for name in ('status','check','smoke','memory','collect','voice-ui','shell'):sub.add_parser(name)
    batch=sub.add_parser('batch');batch.add_argument('--count',required=True,type=int)
    lib=sub.add_parser('materials');lib.add_argument('folder')
    a=parser.parse_args();os.environ.update(env())
    for path in (SCOPE,SCOPE.parent/'chronicle',ROOT/'work/revision-tools/pylib'):sys.path.insert(0,str(path))
    if a.action in (None,'status'):status()
    elif a.action=='check':
        from quality_check import validate
        validate()
    elif a.action=='smoke':
        from quality_check import smoke
        smoke()
    elif a.action=='memory':memories()
    elif a.action=='voice-ui':voice_ui()
    elif a.action=='shell':
        subprocess.run([str(KIT/'runtime/native/powershell/pwsh.exe'),'-NoLogo','-NoProfile'],env=env(),cwd=ROOT,check=True)
    elif a.action=='materials':choose_materials(a.folder)
    elif a.action=='collect':
        subprocess.run([str(KIT/'runtime/native/powershell/pwsh.exe'),'-NoProfile','-File',str(SCOPE/'collect-series.ps1'),
                        '-Handle','0'],env=env(),cwd=ROOT,check=True)
    elif a.action=='batch':begin_batch(a.count)

if __name__=='__main__':main()
