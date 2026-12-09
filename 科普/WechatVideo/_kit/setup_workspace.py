"""Rebind the verified project snapshot to this PC. All changes stay in the restored workspace."""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

KIT=Path(__file__).resolve().parent
ROOT=KIT.parent
SCOPE=ROOT/'work/account-series/2025-2026'

def read(path):
    return json.loads(path.read_text('utf-8-sig'))

def save(path,data):
    t=path.with_name(path.name+'.whpending')
    t.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n','utf8')
    t.replace(path)

def env():
    runtime=KIT/'runtime'; env=dict(os.environ)
    paths=[runtime/'python',runtime/'node/bin',runtime/'native/powershell',runtime/'native/git/cmd',ROOT/'work/hyperframes-tools/ffmpeg/bin']
    python_paths=os.pathsep.join(str(p) for p in (ROOT/'work/revision-tools/pylib',KIT/'style-library/python'))
    env.update(PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1',PYTHONPATH=python_paths,
               WANWUHUI_RUNTIME=str(runtime),HYPERFRAMES_BROWSER_PATH=str(KIT/'apps/Chrome/chrome.exe'),
               HYPERFRAMES_NO_TELEMETRY='1',PATH=os.pathsep.join(str(x) for x in paths)+os.pathsep+env.get('PATH',''))
    env['LEMO_OPUSCAR_HOME']=str(KIT/'style-library/Lemo-Opuscar')
    env['PLAYWRIGHT_CHROME']=env['HYPERFRAMES_BROWSER_PATH']
    return env

def rebind(value, mapping):
    if isinstance(value,list):return [rebind(v,mapping) for v in value]
    if isinstance(value,dict):return {k:rebind(v,mapping) for k,v in value.items()}
    if not isinstance(value,str) or not re.match(r'^(?:[A-Za-z]:[\\/]|\\\\)',value):return value
    existing=Path(value)
    for original,target in mapping:
        if existing.is_relative_to(original):
            return str(target/existing.relative_to(original))
    return value

def configure_voice_runtime(voice_runtime):
    base=next(d for d in (voice_runtime/'.python').glob('cpython-*') if (d/'python.exe').is_file())
    venv=voice_runtime/'project/.venv'
    path=venv/'pyvenv.cfg'
    path.write_text(re.sub(r'^home\s*=.*$',lambda m:'home = '+str(base),path.read_text('utf8'),flags=re.M),'utf8')
    # uv's Windows launcher embeds the creating machine's original python.exe.
    # The official CPython redirectors read this workspace's pyvenv.cfg.
    for name in ('python.exe','pythonw.exe'):
        shutil.copy2(base/'Lib/venv/scripts/nt'/name,venv/'Scripts'/name)
    (venv/'Lib/site-packages/_editable_impl_omnivoice.pth').write_text('../../..\n','ascii')
    probe="import importlib.util,json,sys;print(json.dumps([sys.base_prefix,sys.prefix,importlib.util.find_spec('omnivoice').origin]))"
    raw=subprocess.check_output([str(venv/'Scripts/python.exe'),'-X','utf8','-c',probe],env=dict(os.environ,PYTHONPATH='',PYTHONUTF8='1'))
    actual_base,actual_env,package=(Path(p).resolve() for p in json.loads(raw))
    if actual_base!=base.resolve() or actual_env!=venv.resolve() or not package.is_relative_to(voice_runtime/'project/omnivoice'):
        raise ValueError('配音 Python 或 OmniVoice 模块没有载入本工作区的副本')

def allow_cold_voice_start():
    backend=KIT/'apps/VoiceStudio/resources/backend/engines/cosyvoice_gguf/process.py'
    original=backend.read_bytes()
    before=b'deadline = time.monotonic() + 60'
    after=b'deadline = time.monotonic() + 360'
    if after in original:return
    if hashlib.sha256(original).hexdigest()!='890c6d2fc49d18f50f4cb53d8b0362a0baedb0c07c333256c475e1a9138d2511':
        raise ValueError('配音服务版本发生变化，请复核冷启动配置')
    patched=original.replace(before,after).replace(b'within 60 s:',b'within 360 s:')
    temp=backend.with_suffix('.whinstall')
    temp.write_bytes(patched)
    temp.replace(backend)

def configure(material=None):
    snap=read(KIT/'snapshot.json')
    layout=KIT/'empty-directories.json'
    if layout.is_file():
        for entry in read(layout):
            rel=Path(entry)
            if rel.is_absolute() or rel.drive or '..' in rel.parts:raise ValueError('无效的原目录 '+entry)
            (ROOT/rel).mkdir(parents=True,exist_ok=True)
    prior_file=KIT/'machine.json'
    prior=read(prior_file) if prior_file.exists() else {}
    store=Path(material or prior.get('materials') or KIT/'materials').resolve()
    if not store.is_dir():raise FileNotFoundError(store)
    old=Path(snap['sourceRoot'])
    mapping=[(Path(snap['sourceMaterial']),store),(old,ROOT)]
    if prior:
        mapping.extend([(Path(prior['materials']),store),(Path(prior['root']),ROOT)])
    mapping.sort(key=lambda item:len(str(item[0])),reverse=True)
    archive=KIT/'context/source-configuration'
    archive.mkdir(parents=True,exist_ok=True)
    def patch(path,extra=None):
        if not path.is_file():return
        before=read(path);after=rebind(before,mapping)
        if extra:extra(after)
        if after!=before:
            timing=path.stat().st_mtime_ns
            save(path,after);os.utime(path,ns=(timing,timing))
    for name in ('制作规则.json','旁白方案.json','制片批次.json'):
        if not (archive/name).is_file():shutil.copy2(SCOPE/name,archive/name)
    def rules(d):
        d['素材']['共享目录']=str(store)
        d['项目迁移']=read(KIT/'transfer-rule.json')
    patch(SCOPE/'制作规则.json',rules)
    for pattern in ('*/delivery.json','*/素材断点.json'):
        for file in SCOPE.glob(pattern):patch(file)
    sys.path.insert(0,str(SCOPE))
    from voice_profile import signature
    signature()  # Validate the current shared voice registry, not a historical profile.
    save(prior_file,{'root':str(ROOT),'materials':str(store),'voiceSetting':'MixCut.settings.voices','voiceRegistry':'万物荟/WWHP/voices/音色登记.json'})
    agent_rules=ROOT/'AGENTS.md'
    heading='## 迁移工作台接续入口'
    original_rules=agent_rules.read_text('utf-8-sig')
    if heading not in original_rules:
        with agent_rules.open('a',encoding='utf8') as file:
            file.write('\n\n'+heading+'\n\n迁移后首次打开项目，先读根目录《新电脑使用手册.md》。项目对话、用户修改及长期记忆位于 _kit/context，当前运行位置在 _kit/machine.json。用 _kit/Workbench.cmd status 核对当前断点，按制作规则及MixCut 当前启用的音色设置接续。历史对话只作记录。项目级技能位于 .agents/skills。\n')
    # Source directory timestamps were restored per file. The historical WeChat reader uses these for relative dates.
    subprocess.run([str(KIT/'runtime/python/python.exe'),'-B',str(SCOPE.parent/'chronicle/update-queue.py')],env=env(),cwd=ROOT,check=True)
    check_kept(snap)
    return store

def check_kept(snap):
    queue=read(SCOPE/'公众号制作队列.json')
    rows=[r for account in queue.values() for r in account['文章']]
    kept=[r for r in rows if r.get('成片')]
    if len(rows)!=snap['articleCount'] or len(kept)!=len(snap['kept']):raise ValueError('目录或保留成片数量发生变化')
    for v in snap['kept']:
        f=ROOT/v['path']
        if not f.is_file():
            sys.path.insert(0,str(SCOPE))
            from voice_profile import archived_delivery
            f=archived_delivery(SCOPE/v['episode'])
            if not f:raise FileNotFoundError('历史交付片未找到或台账哈希不符：'+v['episode'])
        with f.open('rb') as inp:digest=hashlib.file_digest(inp,'sha256').hexdigest()
        if digest!=v['sha256']:raise ValueError('成片哈希校验失败 '+v['episode'])
    now=next_candidate(queue)
    if now!=snap['next']:raise ValueError(f'下一篇与源断点不同 {now}')
    print('恢复了',len(rows),'篇目录和',len(kept),'条已验收成片。下一篇',now,flush=True)

def next_candidate(queue):
    front=[]
    for name,batch in queue.items():
        row=next((r for r in batch['文章'] if not r.get('成片') and r['状态'] not in ('初版已清理','付费跳过')),None)
        if row:front.append([row['日期'],row.get('时间',''),name,row['序号'],row['标题']])
    return min(front) if front else None

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    args=parser.parse_args()
    configure()
