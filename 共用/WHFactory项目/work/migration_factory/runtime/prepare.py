"""Relocate an extracted copy and keep its normal project command as the entry point."""
import argparse
import json
import os
import re
import sqlite3
from pathlib import Path

HERE = Path(__file__).resolve().parent
ORIGINAL_HOME = 'C:/Users/Administrator'
ORIGINAL_PROJECT = ORIGINAL_HOME+'/Documents/Codex/2026-11-23/https-github-com-roshangh-mixcut-windows'
ORIGINAL_H = ORIGINAL_HOME+'/Documents/Codex/2026-11-24/h/work'
ORIGINAL_OPENINGS = ORIGINAL_HOME+'/Documents/Codex/2026-11-24/she/outputs'
ORIGINAL_WECHAT = ORIGINAL_HOME+'/xwechat_files/wxid_9bsemgr1zrzc12_12ed/msg'
PORTABLE_CMD = r"""@echo off
setlocal
"%~dp0..\runtime\python\python.exe" -B -u -X utf8 "%~dp0work\migration_factory\runtime\run.py" %*
exit /b %errorlevel%
"""


def atomic_text(path, text, encoding='utf8'):
    temp = path.with_name(path.name+'.migration-tmp')
    temp.write_text(text,encoding=encoding)
    os.replace(temp,path)


def make_mappings(root, old_root):
    refs = root/'voice-assets/references'
    mappings = [(ORIGINAL_PROJECT,root/'project'), (ORIGINAL_OPENINGS,root/'media/openings'),
                ('E:/素材共享',root/'media/shared'),(ORIGINAL_H,root/'runtime/history/h-work'),
                (ORIGINAL_WECHAT+'/file/2026-11',refs),(ORIGINAL_WECHAT+'/video/2026-11',refs),
                (ORIGINAL_HOME+'/Desktop/11月25日.mp3',refs/'11月25日.mp3'),
                (ORIGINAL_HOME+'/AppData/Roaming/MixCut',root/'runtime/mixcut-store'),
                (ORIGINAL_HOME+'/AppData/Local/MixCut',root/'runtime/mixcut-store'),
                (ORIGINAL_HOME+'/AppData/Local/Programs/MixCut',root/'runtime/MixCut'),
                (ORIGINAL_HOME+'/AppData/Roaming/OmniVoice',root/'voice-assets/roaming/OmniVoice'),
                (ORIGINAL_HOME+'/AppData/Local/Programs/VoiceStudio',root/'voice-assets/local/Programs/VoiceStudio'),
                (ORIGINAL_HOME+'/AppData/Local/OmniVoice',root/'voice-assets/local/OmniVoice')]
    if old_root and Path(old_root)!=root:
        mappings.insert(0,(Path(old_root).as_posix(),root))
    return [(a.casefold(),b) for a,b in mappings]


def relocate(value, mappings):
    if isinstance(value,str):
        normalized = value.replace('\\','/')
        lower = normalized.casefold()
        for old, dest in mappings:
            if lower==old or lower.startswith(old+'/'):
                tail = normalized[len(old):].lstrip('/')
                return str(dest/tail) if tail else str(dest)
    elif isinstance(value,list):
        return [relocate(v,mappings) for v in value]
    elif isinstance(value,dict):
        return {relocate(k,mappings):relocate(v,mappings) for k,v in value.items()}
    return value


def local_sources(work):
    for name in ('wanwuhui_1125','trial','voicestudio'):
        base=work/name
        for directory, subdirs, files in os.walk(base):
            subdirs[:]=[s for s in subdirs if not (s.startswith(('VoiceStudio-','omnivoice.cpp-')) or s in
                        {'__pycache__','.git','node_modules','site-packages'})]
            for name in files:
                if name.endswith(('.json','.py')):
                    yield Path(directory)/name


def patch_code(text):
    rewrites = [
        (r'''Path\(os\.environ\[["']LOCALAPPDATA["']\]\)\s*/\s*["']Programs/MixCut/bin((?:/[^"']*)?)["']''',
         lambda m: '(BUNDLE / '+repr('runtime/MixCut/bin'+m[1])+')'),
        (r'''Path\(os\.environ\[["']LOCALAPPDATA["']\]\)\s*/\s*["']Programs["']\s*/\s*["']MixCut["']\s*/\s*["']bin["']''',
         "(BUNDLE / 'runtime/MixCut/bin')"),
        (r'''Path\.home\(\)\s*/\s*["']Documents/Codex/2026-11-24/h/work([^"']*)["']''',
         lambda m: '(BUNDLE / '+repr('runtime/history/h-work'+m[1])+')'),
        (r'''Path\.home\(\)\s*/\s*["']Desktop/11月25日.mp3["']''', "(BUNDLE / 'voice-assets/references/11月25日.mp3')"),
        (r'''Path\.home\(\)\s*/\s*["']xwechat_files/[^"']*/msg/video/2026-11["']''', "(BUNDLE / 'voice-assets/references')"),
        (r'''Path\.home\(\)\s*/\s*["']\.cache/codex-runtimes/codex-primary-runtime/dependencies/native/powershell/pwsh.exe["']''',
         "(BUNDLE / 'runtime/pwsh/pwsh.exe')"),
        (r'''Path\(r?["']E:/素材共享([^"']*)["']\)''',lambda m: '(BUNDLE / '+repr('media/shared'+m[1])+')'),
        (r'''Path\(r?["']C:/Users/Administrator/Documents/Codex/2026-11-24/h/work([^"']*)["']\)''',
         lambda m: '(BUNDLE / '+repr('runtime/history/h-work'+m[1])+')'),
        (r'''Path\(r?["']C:/Users/Administrator/Documents/Codex/2026-11-24/she/outputs["']\)''', "(BUNDLE / 'media/openings')"),
        (r'''Path\(r?["']C:/Users/Administrator/Documents/Codex/2026-11-24/https-pcp-kuaizi-co-creative-v5share/work/copy-1125/scripts.json["']\)''',
         "(BUNDLE / 'runtime/history/scripts.json')"),
        (r"""'C:/Windows/Fonts/'\+""", """str(BUNDLE / 'runtime/fonts')+'/' +"""),
        (r"""Path\(os.environ\['WINDIR'\]\)/'Fonts'""", "(BUNDLE / 'runtime/fonts')"),
    ]
    updated=text
    for src,dest in rewrites:
        updated=re.sub(src,dest,updated)
    if updated!=text and 'from factory_locations import BUNDLE' not in updated:
        # The edited entry points have no future imports. Keep docstrings and
        # encoding/shebang declarations intact when adding the dependency.
        import ast
        module=ast.parse(updated)
        expressions=module.body
        header=0
        for statement in expressions:
            if ((isinstance(statement,ast.Expr) and isinstance(statement.value,ast.Constant)
                 and isinstance(statement.value.value,str)) or
                (isinstance(statement,ast.ImportFrom) and statement.module=='__future__')):
                header=statement.end_lineno
            else:
                break
        lines=updated.splitlines(keepends=True)
        lines.insert(header,'from factory_locations import BUNDLE\n')
        updated=''.join(lines)
    return updated


def prepare(root):
    root=root.resolve(strict=True)
    project=root/'project'
    work=project/'work'
    state=project/'.portable-render.json'
    if not (root/'runtime/python/python.exe').is_file() or not (work/'wanwuhui_1125/制作规则.json').is_file():
        raise ValueError(f'请选择含 project、runtime 和 media 的解包目录：{root}')
    old=json.loads(state.read_text('utf8'))['root'] if state.is_file() else None
    mappings=make_mappings(root,old)
    counts={'json':0,'python':0}
    for file in local_sources(work):
        if not file.stat().st_size:
            continue
        if file.suffix=='.py':
            text=file.read_text('utf-8-sig')
            updated=patch_code(text)
            if updated!=text:
                atomic_text(file,updated)
                counts['python']+=1
        elif file.suffix=='.json':
            data=file.read_bytes()
            if not any(s in data.lower() for s in (b':/',b':\\',b':\\u005c')):
                continue
            doc=json.loads(data.decode('utf-8-sig'))
            new=relocate(doc,mappings)
            if new!=doc:
                atomic_text(file,json.dumps(new,ensure_ascii=False,indent=2)+'\n')
                counts['json']+=1
    store=root/'runtime/mixcut-store/mixcut.db'
    if store.is_file():
        with sqlite3.connect(store) as conn:
            for uid,video,thumb in conn.execute('select Id,LocalPath,ThumbnailPath from Videos').fetchall():
                new_video, new_thumb=relocate(video,mappings),relocate(thumb,mappings)
                if (video,thumb)!=(new_video,new_thumb):
                    conn.execute('update Videos set LocalPath=?,ThumbnailPath=? where Id=?',(new_video,new_thumb,uid))
    cmd=project/'执行工厂混剪.cmd'
    if cmd.read_text('utf-8-sig')!=PORTABLE_CMD:
        atomic_text(cmd,PORTABLE_CMD,'ascii')
    atomic_text(state,json.dumps({'root':str(root),'layout_version':1},ensure_ascii=False,indent=2))
    print('已配置剪辑环境',root,counts,flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--root',type=Path,default=HERE.parents[3])
    args=parser.parse_args()
    prepare(args.root)
