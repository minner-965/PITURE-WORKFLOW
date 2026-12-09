"""Read-only synchronization audit. JSON output is suitable for app startup."""
from runtime_paths import path as runtime_path
import argparse
import ast
import hashlib
import json
import os
import subprocess
import re
import sys
from pathlib import Path

DEFAULT_ROOT = Path(str(runtime_path('workspace')))
OLD_IDS = ('9524645c', '49461514', 'b86d719d', 'f621cfa7', '5f44ffc0',
           '4e06f14f', '5aa317e6', '2c132252')
CHECKS = {'old_voice','installed_resources','generated_rules','packaging','shared_functions','hardcoded_music','hardcoded_layout','publishing_limits','retired_text_model'}
RETIRED_TEXT_MODEL = re.compile(r'(?i)\bqwen3[-_\s]*4b(?![a-z0-9])')

def text(path): return path.read_text(encoding='utf-8-sig')
def digest(path):
    with path.open('rb') as stream: return hashlib.file_digest(stream, 'sha256').hexdigest()
def issue(check, severity, path, message):
    return {'check':check,'severity':severity,'path':str(path),'message':message}

def audit_installer(content, installer, add):
    version_match = re.search(r'#define MyAppVersion "([0-9.]+)"', text(installer / 'MixCut.iss'))
    if not version_match:
        add('packaging','error',installer,'无法确定安装包版本')
        return
    version = version_match.group(1)
    output = installer / 'out'
    if not output.is_dir():
        return
    manifest = output / f'MixCut-{version}-payload-sha256.json'
    try:
        spec = json.loads(text(manifest))
        payload = {row['path'].replace('\\','/'):row['sha256'] for row in spec['files']}
        package = f'MixCut-Setup-v{version}-win-x64'
        exe = output / (package + '.exe')
        if not exe.is_file() or not any(p.stat().st_size for p in output.glob(package + '-*.bin')):
            add('packaging','error',exe,'当前版本的安装程序或分卷缺失')
        for name in ('MixCut.dll','MixCut.CliBridge.exe','MixCut.CliBridge.dll'):
            if not payload.get(name):
                add('packaging','error',manifest,'安装载荷缺少 '+name)
        for original in content.iterdir():
            if not original.is_file() or original.suffix not in ('.py','.json','.cjs') or original.name.startswith('test_') or original.name.endswith('_test.py'):
                continue
            if payload.get('Resources/Brand/'+original.name) != digest(original):
                add('packaging','error',manifest,'安装载荷和当前生产源不一致：'+original.name)
    except (OSError, ValueError, KeyError, TypeError) as error:
        add('packaging','error',manifest,'安装载荷清单无法验证：'+str(error))

def physical_path(path):
    """Resolve junctions using the opened Windows directory, not lexical normalization."""
    path=Path(path).resolve()
    if os.name != 'nt' or not path.exists(): return str(path)
    import ctypes
    from ctypes import wintypes
    api=ctypes.WinDLL('kernel32',use_last_error=True)
    api.CreateFileW.argtypes=[wintypes.LPCWSTR,wintypes.DWORD,wintypes.DWORD,ctypes.c_void_p,wintypes.DWORD,wintypes.DWORD,wintypes.HANDLE]
    api.CreateFileW.restype=wintypes.HANDLE
    api.GetFinalPathNameByHandleW.argtypes=[wintypes.HANDLE,wintypes.LPWSTR,wintypes.DWORD,wintypes.DWORD]
    api.GetFinalPathNameByHandleW.restype=wintypes.DWORD
    api.CloseHandle.argtypes=[wintypes.HANDLE]
    handle=api.CreateFileW(str(path),0,7,None,3,0x02000000,None)
    if handle==wintypes.HANDLE(-1).value: raise OSError(ctypes.get_last_error(),'无法读取运行目录物理路径')
    try:
        buf=ctypes.create_unicode_buffer(32768)
        n=api.GetFinalPathNameByHandleW(handle,buf,len(buf),0)
        if not n or n>=len(buf): raise OSError(ctypes.get_last_error(),'无法读取运行目录物理路径')
        return buf.value
    finally: api.CloseHandle(handle)

def rewrite_auto_queue_present(source):
    """Reject the historical ID-only filter that silently skipped rewritten drafts."""
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign) or not any(isinstance(t,ast.Name) and t.id=='new_drafts' for t in node.targets):
            continue
        value=node.value
        if (isinstance(value,ast.IfExp) and isinstance(value.test,ast.Name) and value.test.id=='rewrite'
                and isinstance(value.body,ast.List) and any(isinstance(e,ast.Name) and e.id=='replacement' for e in value.body.elts)):
            return True
    return False


def audit_retired_text_model(root, source, install, runtime, add):
    wechat = root / 'WechatVideo'
    content = root / '矩阵制片/content'
    series = wechat / 'work/account-series'
    four = wechat / 'work/four-accounts-2025-2026'
    kit = wechat / '_kit'
    skill = root / '.agents/skills/wanwuhui-science-video'
    active_dirs = (content, source / 'Resources/Brand', source / 'Resources/Prompts',
                   install / 'Resources/Brand', install / 'Resources/Prompts',
                   install / 'cli-bridge-v20/Resources/Brand', install / 'cli-bridge-v20/Resources/Prompts',
                   kit, kit / 'production-updates', series / '2025-2026',
                   series / 'chronicle', four, four / 'tools', skill, skill / 'scripts', skill / 'references')
    files = {wechat / 'AGENTS.md', wechat / '新电脑使用手册.md'}
    files.update((series / '2025-2026').glob('*/directed-audio/配乐听检.py'))
    extensions = {'.py', '.ps1', '.cmd', '.bat', '.md', '.json', '.jsonl', '.toml', '.cjs'}
    for directory in active_dirs:
        if directory.is_dir():
            files.update(path for path in directory.iterdir() if path.is_file() and path.suffix in extensions
                         and not path.name.startswith('test_') and not path.name.endswith('_test.py'))
    for subtree in (source / 'Services/Content', source / 'Views', source.parent / 'MixCut.CliBridge'):
        files.update(path for path in subtree.glob('*.cs') if path.is_file())
    for path in sorted(files):
        if not path.is_file():
            continue
        try:
            for number, line in enumerate(text(path).splitlines(), 1):
                if RETIRED_TEXT_MODEL.search(line):
                    add('retired_text_model', 'error', path, f'第 {number} 行仍引用已停用的本机文本模型')
        except (OSError, UnicodeError) as error:
            add('retired_text_model', 'error', path, '无法检查活动模型引用：' + str(error))
    for directory in (wechat / 'work/revision-tools', kit / 'models', install, runtime / 'runtime'):
        for folder, _dirs, names in os.walk(directory, onerror=lambda error: None):  # dead junctions after cleanup are skipped
            for name in names:
                if name.endswith('.gguf') and RETIRED_TEXT_MODEL.search(name):
                    add('retired_text_model', 'error', Path(folder) / name, '发现已停用的本机文本模型文件')


def audit_production_voices(root, add, packaged=()):
    content = root / '矩阵制片/content'
    wechat = root / 'WechatVideo'
    series = wechat / 'work/account-series/2025-2026'
    chronicle = series.parent / 'chronicle'
    four = wechat / 'work/four-accounts-2025-2026'
    skill = root / '.agents/skills/wanwuhui-science-video'

    # Episode receipts, article queues and signed archive manifests are historical data.
    # In the active narrator plan, only approvedDeliveries holds past receipts.
    live = {wechat / 'AGENTS.md', wechat / '新电脑使用手册.md', skill / 'SKILL.md',
            skill / 'assets/example-plan.json', wechat / '_kit/machine.json',
            series / '制作规则.json', series / '旁白方案.json', series / '制片批次.json'}
    for directory in (series, chronicle, four, four / 'tools', skill / 'scripts',
                      wechat / '_kit', wechat / '_kit/production-updates'):
        for ext in ('*.py', '*.ps1', '*.cmd', '*.md'):
            live.update(p for p in directory.glob(ext) if not p.name.startswith('test_'))
    for path in sorted(live):
        try:
            source = text(path)
            if path == series / '旁白方案.json':
                config = json.loads(source)
                config.pop('approvedDeliveries', None)
                source = json.dumps(config, ensure_ascii=False, indent=2)
            for number, line in enumerate(source.splitlines(), 1):
                if any(old in line.lower() for old in OLD_IDS):
                    add('old_voice', 'error', path, f'科普活动入口第 {number} 行含旧音色编号')
        except (OSError, UnicodeError, ValueError) as exc:
            add('old_voice', 'error', path, '无法读取科普音色入口：' + str(exc))

    for path in (series / '旁白方案.json', series / '制作规则.json',
                 series / '制片批次.json', skill / 'assets/example-plan.json', wechat / '_kit/machine.json'):
        try:
            config = json.loads(text(path))
            location = (config['声音'].get('音色设置') if path.name == '制作规则.json'
                        else config.get('voiceSetting'))
            if location != 'MixCut.settings.voices':
                add('shared_functions', 'error', path, '当前制片配置未指向 MixCut.settings.voices')
        except (OSError, KeyError, TypeError, AttributeError, ValueError) as exc:
            add('shared_functions', 'error', path, '无法核对制片音色配置：' + str(exc))

    for path in (four / 'compose_observation.py', four / 'general_observation.py'):
        try:
            for node in ast.walk(ast.parse(text(path))):
                if not isinstance(node, ast.Dict):
                    continue
                for key, value in zip(node.keys, node.values):
                    if (isinstance(key, ast.Constant) and key.value == 'voice' and
                            isinstance(value, ast.Constant) and value.value in ('真真', '杨平')):
                        add('shared_functions', 'error', path, f'四号制片计划第 {value.lineno} 行写死音色')
        except (OSError, SyntaxError, UnicodeError) as exc:
            add('shared_functions', 'error', path, '无法核对四号制片计划的音色：' + str(exc))

    # Check the actual caller functions as well as the result in the live database.
    routes = [(content / 'v2_batches.py', 'voice_rotation', 'configured_voices'),
              (content / 'v2_batches.py', 'render_one', 'production_voice'),
              (content / 'v2_video.py', 'render_variant', 'production_voice'),
              (content / 'studio.py', 'state', 'configured_voices'),
              (series / 'voice_profile.py', 'selected_voice', 'configured_voices'),
              (series / 'voicestudio_batch.py', 'record', 'selected_voice'),
              (skill / 'scripts/audio.py', 'record', 'voice_directory'),
              (four / 'batch.py', 'verified_cached_takes', 'signature')]
    for base in ('WHFactory/project', '万物荟/WWHP/factory', '万物荟/WWHP/run/factory'):
        routes.append((root / base / 'work/wanwuhui_1125/record.py', 'take', 'configured_voices'))
    for path, caller, expected in routes:
        try:
            fn = next(node for node in ast.parse(text(path)).body
                      if isinstance(node, ast.FunctionDef) and node.name == caller)
            if not any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                       and n.func.id == expected for n in ast.walk(fn)):
                raise ValueError(f'{caller} 未读取共用入口 {expected}')
        except (OSError, ValueError, SyntaxError, StopIteration) as exc:
            add('shared_functions', 'error', path, f'制片音色路由异常（{caller}）：{exc}')

    database = Path(os.environ.get('MIXCUT_CONTENT_DATA') or root / '矩阵制片/内容生产数据') / 'content.sqlite3'
    probe = """
import json, sqlite3, sys
from pathlib import Path
from contextlib import closing
sys.path[:0] = sys.argv[1:3]
from store import DATA, configured_voices
from runtime_paths import path as runtime_path
from render import load_voice_registry
from v2_batches import voice_rotation
from voice_profile import selected_voice
if ((DATA / 'content.sqlite3').resolve() != Path(sys.argv[3]).resolve() or
    runtime_path('voice_registry') != Path(sys.argv[4]).resolve()):
    raise ValueError('使用了另一份内容库或音色登记')
registered = load_voice_registry()
with closing(sqlite3.connect(Path(sys.argv[3]).resolve().as_uri()+'?mode=ro', uri=True)) as db:
    expected = json.loads(db.execute('SELECT data FROM settings WHERE id=1').fetchone()[0])['voices']
    if (not all(v in registered for v in expected) or configured_voices() != expected or
        voice_rotation(db)['cycle'] != expected or selected_voice() != expected[0]):
        raise ValueError('混剪、科普与 settings.voices 的实际读回不一致')
"""
    registry = runtime_path('voice_registry')
    for directory in (content, *packaged):
        try:
            result = subprocess.run([sys.executable, '-B', '-X', 'utf8', '-c', probe, str(directory),
                                     str(series), str(database), str(registry)], capture_output=True,
                                    encoding='utf-8', errors='replace', timeout=30,
                                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            if result.returncode:
                raise ValueError(result.stderr.strip().splitlines()[-1] if result.stderr.strip() else str(result.returncode))
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            add('shared_functions', 'error', directory, '无法核对混剪和科普使用的音色设置：' + str(exc))

def audit_science_creation(root, add):
    series=root/'WechatVideo/work/account-series/2025-2026'
    kit=root/'WechatVideo/_kit'
    skill=root/'.agents/skills/wanwuhui-science-video'
    try:
        rules=json.loads(text(series/'制作规则.json'))['科普创作']
        rotation=json.loads(text(series/'风格轮换.json'))
        spec={'最低镜数':8,'最短秒':3,'最长秒':5,'标题最长秒':3,'样张数':3,'总览间隔秒':1,'字幕最多行':2,'工具':['HyperFrames','Remotion','Motion Canvas']}
        if (rules['版本']!=rotation['版本'] or rules['登记']!=rotation['登记'] or rules['画面回看条数']!=100 or
            rules['画面回看条数']!=rotation['最近避重条数'] or rules['至少不同项']!=rotation['五项至少不同'] or
            rules['配乐比对']!=rotation['配乐比对'] or rules['逐镜导演']!=spec or rotation['逐镜导演']!=spec):
            raise ValueError('逐镜规则、历史避重或两份政策版本不一致')
        animation=rules.get('动画讲解',{})
        if animation!=rotation.get('动画讲解') or animation.get('实拍最少镜数')!=1 or animation.get('实拍最多镜数')!=3 or animation.get('变化最少项数')!=2:
            raise ValueError('动画讲解规则和实拍数量不同步')
        calls_required=('kind','narration','action','subject','changes')
        if any(x not in animation.get('每镜字段',[])+animation.get('动画证据字段',[]) for x in calls_required):
            raise ValueError('动画镜口播、动作或证据字段未同步')
        framing=rules.get('实拍画框',{})
        if framing!=rotation.get('实拍画框') or framing.get('允许宽度比例')!=[0.78,0.92] or framing.get('字幕避让区')!=[0,1480,1080,220]:
            raise ValueError('实拍画框、字幕避让和规则副本不一致')
        if set(framing.get('字段',[]))!={'rect','titleRect','title','fit','borderPx','cornerRadiusPx','source'}:
            raise ValueError('实拍画框声明字段不一致')
        history=ast.parse(text(kit/'science_history.py'))
        policy=next(n.value.value for n in history.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='POLICY' for t in n.targets) and isinstance(n.value,ast.Constant))
        if policy!=rules['版本']: raise ValueError('历史签收政策版本和制作规则不一致')
        def calls(path, function, *wanted):
            tree=ast.parse(text(path)); fn=next(n for n in tree.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name==function)
            found={getattr(n.func,'id',getattr(n.func,'attr','')) for n in ast.walk(fn) if isinstance(n,ast.Call)}
            missing=set(wanted)-found
            if missing: raise ValueError(f'{path.name} 的 {function} 缺少调用 {sorted(missing)}')
        routes=[(kit/'science_workflow.py','visual_project',('validate_genre',)),
                (kit/'science_workflow.py','render',('visual_project','draw','check','postrender')),
                (kit/'science_workflow.py','draw',('visual_project','build_picture')),
                (kit/'science_shot_render.py','build_picture',('render','probe','sha')),
                (kit/'science_picture_qc.py','check',('frames','digest','save','validate_genre','local_animation','validate_frame','audit_pixels')),
                (kit/'science_history.py','postrender',('fingerprint','audio','put','save')),
                (root/'矩阵制片/workbench.py','render_single',('render',)),
                (series/'automatic.py','build',('render',)),
                (root/'矩阵制片/delivery.py','handoff',('require_delivery',))]
        for path,fn,expected in routes: calls(path,fn,*expected)
        workflow=ast.parse(text(kit/'science_workflow.py'))
        visual=next(n for n in workflow.body if isinstance(n,ast.FunctionDef) and n.name=='visual_project')
        literals={n.value for n in ast.walk(visual) if isinstance(n,ast.Constant) and isinstance(n.value,str)}
        if not {'title','url','license','https://','local:original','原创'} <= literals:
            raise ValueError('逐镜作者入口未验证参考标题、HTTPS 来源和许可')
        genre=ast.get_source_segment(text(kit/'science_picture_qc.py'),next(n for n in ast.parse(text(kit/'science_picture_qc.py')).body if isinstance(n,ast.FunctionDef) and n.name=='validate_genre'))
        calls(kit/'science_picture_qc.py','validate_genre','validate_frame')
        calls(kit/'science_framing_qc.py','validate_frame','intersects','check_output')
        calls(kit/'science_framing_qc.py','audit_pixels','percentile')
        framing_tree=ast.parse(text(kit/'science_framing_qc.py'))
        framing_constants={n.value for n in ast.walk(framing_tree) if isinstance(n,ast.Constant) and isinstance(n.value,(int,float))}
        if not {0.78,0.92,1480,220}.issubset(framing_constants):
            raise ValueError('实际画框宽度或字幕避让阈值未同步')
        if any(token not in genre for token in ('图解动画','实拍','narration','action','subject','changes','visualAssets','placement')):
            raise ValueError('动画讲解的逐镜字段、实拍及单物件校验不完整')
        draw=next(n for n in workflow.body if isinstance(n,ast.FunctionDef) and n.name=='draw')
        draw_src=ast.get_source_segment(text(kit/'science_workflow.py'),draw)
        if any(x in draw_src for x in ('ImageDraw','Image.new','layout.py','FORMS','render_fixed')):
            raise ValueError('逐镜入口仍含固定绘图')
        qc=ast.parse(text(kit/'science_picture_qc.py'))
        qcfn=next(n for n in qc.body if isinstance(n,ast.FunctionDef) and n.name=='check')
        qcsrc=ast.get_source_segment(text(kit/'science_picture_qc.py'),qcfn)
        fields={'qcVersion','actualShotCount','actualSegments','longestCompositionSeconds','boundaries','sourceMeanError','duplicateFrames','structureDifference','colorBlockDifference','detectedCuts','structureJump','pixelJump','localMotion95','persistence','coverage','animationEvidence','footageFraming'}
        keys={k.arg for n in ast.walk(qcfn) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=='dict' for k in n.keywords}
        if not fields <= keys or not all(token in qcsrc for token in ('zip(decoded_features,decoded_features[1:])', 'zip(decoded_small,decoded_small[1:])', 'np.percentile(context,95)', 'baseline*3.', 'persistence=structure_distance(', 'coverage<.30', 'len(segments)<8', 'longest>5', 'duplicated', 'source_frames')):
            raise ValueError('逐帧质检缺少真实镜数、接缝重复或同构检测')
        if not any(isinstance(n,ast.keyword) and n.arg=='qcVersion' and isinstance(n.value,ast.Constant) and n.value.value==5 for n in ast.walk(qcfn)):
            raise ValueError('逐帧质检版本不是 5')
        for filename in ('science_workflow.py','science_picture_qc.py','science_framing_qc.py','science_shot_render.py','science_promote_pair.py','science_history.py','science_fingerprints.py','science_score_audio.py'):
            ast.parse(text(kit/filename))
        for doc in (root/'WechatVideo/AGENTS.md',skill/'SKILL.md',skill/'references/direction.md'):
            value=text(doc)
            if '## 科普逐篇创作' not in value:
                raise ValueError(f'{doc} 缺少逐镜规则章节')
            value=value.split('## 科普逐篇创作',1)[1]
            required=('三种不同讲法','三张样张','至少 8 个镜头','每镜 3 至 5 秒','大标题只在开场约 3 秒',
                      'HyperFrames','Remotion','Motion Canvas','字幕每屏最多两行','同一构图超过 5 秒',
                      '重复帧','每秒抽一帧','最近 100 条','每对至少四项不同','全部历史片','移调和变速仍计为重复','许可','HyperFrames 为主','实拍 1 至 3 镜','透明单物件','导演成片复核.json')
            missing=[word for word in required if word not in value]
            if missing: raise ValueError(f'{doc} 未同步逐镜导演规则：{missing}')
            if any(old in value for old in ('人物、物件和自有实拍铺满竖幅','围绕一个主画面讲到底')):
                raise ValueError(f'{doc} 仍有旧画面规则')
    except (OSError,KeyError,StopIteration,TypeError,ValueError,SyntaxError) as err:
        add('shared_functions','error',series,'科普创作入口或规则不一致：'+str(err))


def audit_science_writing(root, add, factory_baseline=None):
    wechat=root/'WechatVideo'
    scope=wechat/'work/account-series/2025-2026'
    editor=scope/'editor.py'
    if not editor.is_file():return 0
    copy=wechat/'_kit/production-updates/editor.py'
    if not copy.is_file() or digest(editor)!=digest(copy):
        add('science_writing','error',copy,'安装更新副本与科普编辑器不同步')
    routes=[(editor,'write_plan','semantic_review'),(editor,'write_plan','check_spoken_pace'),(editor,'repair_company_closing','make'),
            (scope/'run_batch.py','produce','repair_company_closing'),
            (wechat/'work/four-accounts-2025-2026/batch.py','draft','write_plan')]
    for file,function,callee in routes:
        try:
            tree=ast.parse(text(file))
            entry=next(node for node in tree.body if isinstance(node,ast.FunctionDef) and node.name==function)
            if not any(isinstance(n,ast.Call) and (getattr(n.func,'id',None)==callee or
                       getattr(n.func,'attr',None)==callee) for n in ast.walk(entry)):
                # The two-account branch uses the two matching call targets in a conditional expression.
                if not any(isinstance(n, ast.Name) and n.id==callee for n in ast.walk(entry)):
                    raise ValueError(f'{function} 未接入科普统一入口 {callee}')
            if 'default_ending' in text(file) or '以当时作者的口吻定位时间' in text(file):
                raise ValueError('仍存在科普旧写法')
        except (OSError,SyntaxError,StopIteration,ValueError) as error:
            add('science_writing','error',file,str(error) or '科普写稿入口缺失')
    try:
        rules=json.loads(text(scope/'制作规则.json'))['文案']
        if '新稿公司收尾' in rules or not rules['科普新稿']['跨境用语来源'].endswith('rewrite-wanwuhui-videos/SKILL.md'):
            raise ValueError('科普写稿规则仍有旧收尾或跨境用语来源错误')
        pace=rules['科普新稿']['节奏']
        if (pace['镜数'],pace['口播字数'],pace['估算秒数'],pace['每镜句数'])!=(5,[140,180],[30,40],[1,2]):
            raise ValueError('科普口播的镜数、字数、估算时长或每镜句数限制不同步')
    except (OSError,KeyError,ValueError) as error:
        add('science_writing','error',scope/'制作规则.json',str(error))
    if not factory_baseline:return 0
    try:
        snapshot=json.loads(text(Path(factory_baseline)))
        if not isinstance(snapshot,dict) or not snapshot:
            raise ValueError('工厂写稿改动前的哈希清单为空')
        skill=root/'.agents/skills/rewrite-wanwuhui-videos'
        previous={name for name in snapshot if name.startswith('.agents/skills/rewrite-wanwuhui-videos/')}
        current={p.relative_to(root).as_posix() for p in skill.rglob('*') if p.is_file()}
        if previous!=current:
            add('science_factory_baseline','error',skill,'工厂文案 skill 文件清单已变')
        for name,wanted in snapshot.items():
            path=(root/name).resolve()
            if not path.is_relative_to(root.resolve()) or not path.is_file() or digest(path)!=wanted:
                add('science_factory_baseline','error',path,'第 11 步要求保护的工厂写稿文件已变')
        return len(snapshot)
    except (OSError,TypeError,ValueError) as error:
        add('science_factory_baseline','error',Path(factory_baseline),str(error))
        return 0


def audit(root, install=None, build=None, full=False, factory_baseline=None):
    root=Path(root); content=root/'矩阵制片/content'; source=root/'WHFactory/project/work/mixcut-windows-main/src/MixCut'
    install=Path(install) if install else root/'矩阵制片/程序/MixCut'
    results=[]
    def add(check,severity,path,message): results.append(issue(check,severity,path,message))
    installer = source.parent.parent / 'installer'
    if full and (installer/'MixCut.iss').is_file():
        audit_installer(content,installer,add)
    protected = audit_science_writing(root,add,factory_baseline or os.environ.get('MIXCUT_SCIENCE_FACTORY_BASELINE'))
    from runtime_root import runtime_root
    actual_root=runtime_root()
    audit_retired_text_model(root, source, install, actual_root, add)
    def check_physical(path):
        try:
            physical=physical_path(path)
            normalized=physical.replace('\\','/').casefold()
            if '/packages/openai.codex_' in normalized:
                add('installed_resources','error',path,'运行路径实际落入 Codex 包私有目录：'+physical)
        except OSError as exc:
            add('installed_resources','error',path,'无法检查运行路径物理位置：'+str(exc))
    for path in (actual_root,actual_root/'sidecar',actual_root/'sidecar/current.txt',
                 actual_root/'sidecar/state',actual_root/'sidecar/state/cookies'):
        check_physical(path)
    bridge=install/'cli-bridge-v20'/'MixCut.CliBridge.exe'
    if bridge.is_file():
        try:
            env=os.environ.copy(); sdk=root/'WHFactory/project/work/sdk'
            if sdk.is_dir(): env.setdefault('DOTNET_ROOT',str(sdk))
            completed=subprocess.run([str(bridge)],input=json.dumps({'action':'runtime-paths'}).encode(),
                capture_output=True,timeout=20,env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            response=json.loads(completed.stdout.decode('utf8').splitlines()[-1])
            if completed.returncode or not response.get('ok'): raise ValueError('安装版 bridge 不支持运行路径回读')
            paths=response['result']
            for field in ('root','database','sidecar'): check_physical(paths[field])
            if os.path.normcase(os.path.normpath(physical_path(paths['root']))) != os.path.normcase(os.path.normpath(physical_path(actual_root))):
                add('installed_resources','error',bridge,'安装版 CLI 的运行根与当前正式根不一致')
            if os.path.normcase(os.path.normpath(physical_path(paths['sidecar']))) != os.path.normcase(os.path.normpath(physical_path(actual_root/'sidecar'))):
                add('installed_resources','error',bridge,'安装版 CLI 的发布组件根不一致')
            main_dll=install/'MixCut.dll'; bridge_dll=bridge.parent/'MixCut.dll'
            if not main_dll.is_file() or not bridge_dll.is_file() or digest(main_dll)!=digest(bridge_dll):
                add('installed_resources','error',bridge_dll,'桌面与 CLI 使用的 MixCut.dll 不一致')
        except (OSError,ValueError,KeyError,IndexError,UnicodeError,subprocess.TimeoutExpired) as exc:
            add('installed_resources','error',bridge,'无法回读安装版 CLI 运行路径：'+str(exc))
    manifest=content/'sync_features.json'; registry={}
    try:
        registry=json.loads(text(manifest)); features=registry['features']
        modules={p.name for p in content.glob('*.py') if not p.name.startswith('test_') and not p.name.endswith('_test.py')}
        missing=modules-set(registry.get('registered_modules', []))
        assets={p.name for p in content.glob('*.cjs')}
        missing |= assets-set(registry.get('registered_assets', []))
        missing |= set(registry.get('registered_modules', []))-modules
        missing |= set(registry.get('registered_assets', []))-assets
        if missing: raise ValueError('新增模块未登记：'+', '.join(sorted(missing)))
        for name in registry.get('registered_configs', []):
            if Path(name).name != name or not (content/name).is_file():
                raise ValueError('已登记的运行配置缺失：'+name)
        if 'source_caption_rules.json' in registry.get('registered_configs', []):
            data_root=Path(os.environ.get('MIXCUT_CONTENT_DATA') or root/'矩阵制片/内容生产数据').resolve()
            config=json.loads(text(content/'source_caption_rules.json'))
            for review in config.get('physical_text_reviews', []):
                path=(data_root/review['review_path']).resolve()
                if not path.is_relative_to(data_root) or not path.is_file() or digest(path)!=review['review_sha256']:
                    raise ValueError('实体文字复核证据缺失或指纹不符')
                evidence=json.loads(text(path))
                if evidence.get('source_sha256')!=review.get('source_sha256'):
                    raise ValueError('实体文字复核的来源指纹不符')
                pairs=[(evidence.get('source_file'),evidence.get('source_sha256')),
                       (evidence.get('evidence_file'),evidence.get('evidence_sha256')),
                       (evidence.get('supplement_file'),evidence.get('supplement_sha256'))]
                pairs.extend((item.get('file'),item.get('sha256')) for item in evidence.get('evidence_files', []))
                for name,expected in pairs:
                    if name and (not expected or not Path(name).is_file() or digest(Path(name))!=expected):
                        raise ValueError('实体文字复核的源片或图片缺失或指纹不符')
        ids=[x['id'] for x in features]
        if len(ids)!=len(set(ids)) or not set().union(*(set(x['checks']) for x in features)) >= CHECKS:
            raise ValueError('功能或检查未完整登记')
        if any(x['status'] not in ('active','pending') or not set(x['checks']) <= CHECKS for x in features):
            raise ValueError('功能状态或检查名无效')
        for feature in features:
            if feature['status']=='pending': add(feature['checks'][0],'pending',manifest,'后续阶段尚未完成：'+feature['id'])
    except (OSError,ValueError,KeyError,TypeError) as e: add('manifest','error',manifest,'功能清单无效：'+str(e))
    try:
        import sync_rules
        for error in sync_rules.run(root): add('generated_rules','error',root,error)
    except Exception as e: add('generated_rules','error',root,'无法检查生成资源：'+str(e))
    if 'v2_generation.py' in registry.get('registered_modules', []):
        generation = content / 'v2_generation.py'
        stages = content / 'stages.py'
        try:
            generation_source, stage_source = text(generation), text(stages)
            if not all(name in generation_source for name in ('skill_text()', 'skill_options(policy', 'stage_script(', '环节版示范五篇_20261201.md')):
                raise ValueError('口播写稿缺少工作区技能、话术或示范入口')
            if not all(name in stage_source for name in ('rewrite-wanwuhui-videos/SKILL.md', 'rewrite-wanwuhui-videos/references/环节话术.md')):
                raise ValueError('写稿环节未读工作区权威技能')
            for stale in ('content_v2_generation.md', 'script_rewrite_prompt.md', 'service_focus'):
                if stale in generation_source or stale in stage_source:
                    raise ValueError('活动写稿入口仍引用已停用的提示词')
            for current in (generation_source, stage_source, text(source/'Views/ContentProductionView.xaml.cs'), text(root/'万物荟/WWHP/AGENTS.md')):
                if re.search(r'(?<!跨境)电商选品与平台规则', current):
                    raise ValueError('活动写稿入口仍使用旧电商环节名')
        except (OSError, ValueError) as exc:
            add('generated_rules','error',generation,str(exc))
    if 'store.py' in registry.get('registered_modules', []):
        audit_production_voices(root, add, (install / 'Resources/Brand', bridge.parent / 'Resources/Brand'))
        audit_science_creation(root, add)
    files=list(content.glob('*.py')) + list((root/'万物荟/WWHP/scripts').glob('*.py')) + list((root/'WHFactory/project/work/wanwuhui_1125').glob('*.py')) + [root/'万物荟/WWHP/voices/current-profiles.json', root/'万物荟/WWHP/voices/音色登记.json', root/'矩阵制片/内容生产数据/工厂音色版本.json', root/'WHFactory/project/work/wanwuhui_1125/制作规则.json']
    for path in files:
        if path.name.startswith('test_') or path.name in ('check_sync.py','voice_qc.py'): continue
        if not path.is_file(): continue
        for n,line in enumerate(text(path).splitlines(),1):
            if any(old in line.casefold() for old in OLD_IDS): add('old_voice','error',path,f'第 {n} 行仍有旧音色：{line.strip()}')
    project=source/'MixCut.csproj'
    required = ('$(MatrixBrandSource)\\*.py','test_*.py','GenerateSharedRuleResources',
                'factory_excluded_intervals.json','factory_excluded_media.json','music_manual_review.json')
    if not project.is_file() or not all(x in text(project) for x in required):
        add('packaging','error',project,'缺少生产模块、规则资源、测试排除或规则生成')
    brand=install/'Resources/Brand'
    for path in sorted(content.iterdir()):
        if path.suffix not in ('.py','.json','.cjs') or path.name.startswith('test_') or path.name.endswith('_test.py'): continue
        target=brand/path.name
        if not target.is_file(): add('installed_resources','error',target,'安装副本缺少 '+path.name)
        elif digest(path)!=digest(target): add('installed_resources','error',target,'安装副本与生产源不一致：'+path.name)
    prompt_dirs = [source / 'Resources/Prompts', install / 'Resources/Prompts']
    if bridge.is_file() or (bridge.parent / 'Resources/Prompts').exists():
        prompt_dirs.append(bridge.parent / 'Resources/Prompts')
    for directory in prompt_dirs:
        for old in ('content_v2_generation.md', 'script_rewrite_prompt.md'):
            retired = directory / old
            if retired.exists(): add('generated_rules','error',retired,'仍保留已停用的写作提示词')
    for directory in prompt_dirs[1:]:
        for name in ('wanwuhui_script_skill.md', 'wanwuhui_stage_scripts.md', 'wanwuhui_stage_examples.md'):
            src = prompt_dirs[0] / name
            dst = directory / name
            if not src.is_file() or not dst.is_file() or digest(src) != digest(dst):
                add('installed_resources','error',dst,'规则资源缺失或不同步：'+name)
    if 'feishu_adapter.py' in registry.get('registered_modules', []):
        sdk = Path('vendor/feishu-python')
        entry_files = [sdk/'lark_oapi/core/const.py',sdk/'lark_oapi-1.9.0.dist-info/METADATA',
                       sdk/'lark_oapi/api/bitable/v1/resource/app_table_record.py']
        for rel in entry_files:
            canonical = content/rel
            for resources in (brand,bridge.parent/'Resources/Brand'):
                installed = resources/rel
                if not canonical.is_file() or not installed.is_file() or digest(canonical)!=digest(installed):
                    add('installed_resources','error',installed,'飞书 SDK 1.9.0 安装入口缺失或未同步')
        if not (source/'Services/Content/FeishuNativeBridge.cs').is_file() or 'vendor\\feishu-python' not in text(project):
            add('packaging','error',project,'飞书 SDK 或共用密钥入口未随程序交付')
    if not build:
        build=root/'WHFactory/project/work/mixcut-windows-main/src/MixCut/bin/Release/net8.0-windows'
    if build:
        for name in ('MixCut.exe', 'MixCut.dll'):
            expected=Path(build)/name; actual=install/name
            if not expected.is_file() or not actual.is_file() or digest(expected)!=digest(actual):
                add('installed_resources','error',actual,'安装程序与构建输出缺失或不一致：'+name)
    if 'caption_display.py' in registry.get('registered_modules', []):
        # All three factory entry points load the same caption display implementation.
        factory_paths = [root / base / 'work/wanwuhui_1125' for base in
                         ('WHFactory/project', '万物荟/WWHP/factory', '万物荟/WWHP/run/factory')]
        bridge_file = factory_paths[0] / 'caption_bridge.py'
        for factory_path in factory_paths:
            shim = factory_path / 'caption_bridge.py'
            if not bridge_file.is_file() or not shim.is_file() or digest(shim) != digest(bridge_file):
                add('shared_functions', 'error', shim, '工厂字幕入口未同步')
        if bridge_file.is_file():
            try:
                imports = ast.parse(text(bridge_file))
                if not any(isinstance(node, ast.ImportFrom) and node.module == 'caption_display'
                           and any(name.name == 'display_caption' for name in node.names) for node in ast.walk(imports)):
                    add('shared_functions', 'error', bridge_file, '工厂入口没有引用共用字幕处理')
            except (OSError, SyntaxError, UnicodeError) as exc:
                add('shared_functions', 'error', bridge_file, '工厂字幕入口无法读取：' + str(exc))
    # Check actual call edges in AST, not just text occurrence in comments.
    for rel,func,callee in [('v2_batches.py','render_one','render_variant'),('v2_video.py','render_variant','record_sentences')]:
        path=content/rel
        try:
            tree=ast.parse(text(path)); funcs=[n for n in ast.walk(tree) if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name==func]
            if not funcs or not any(isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id==callee for n in ast.walk(funcs[0])):
                add('shared_functions','error',path,f'{func} 未调用共享的 {callee}')
        except (OSError,SyntaxError) as e: add('shared_functions','error',path,str(e))
    for rel, owner, callee in [('studio.py', 'v2_batches', 'render_one'), ('v2_batches.py', None, 'render_one')]:
        path=content/rel
        try:
            tree=ast.parse(text(path))
            found=any(isinstance(n,ast.Call) and ((owner is None and isinstance(n.func,ast.Name) and n.func.id==callee) or (owner is not None and isinstance(n.func,ast.Attribute) and n.func.attr==callee and isinstance(n.func.value,ast.Name) and n.func.value.id==owner)) for n in ast.walk(tree))
            if not found: add('shared_functions','error',path,'单条或批量入口未调用共同 render_one')
        except (OSError,SyntaxError) as e: add('shared_functions','error',path,str(e))
    # Confirm the automatic pipeline and other production paths call the shared implementation.
    edges=[('v2_video.py','render_variant',None,'_factory_render'),
           ('v2_video.py','render_variant',None,'local_visual_catalog'),
           ('v2_video.py','_pick',None,'is_library_footage'),
           ('v2_video.py','_subtitle_screens',None,'split_spoken_clauses'),
           ('v2_video.py','render_variant',None,'reserve_music'),
           ('v2_video.py','render_variant',None,'sound_effects_enabled'),
           ('v2_video.py','_local_pick',None,'_nutrition_packaging'),
           ('v2_video.py','_missing_terms',None,'_nutrition_packaging'),
           ('network_shots.py','verify_visual',None,'classify_frames'),
           ('network_shots.py','vet_production_shot',None,'verify_auto_cleanup'),
           ('factory_replenish.py','auto_find',None,'vet_production_shot'),
           ('shot_cleanup.py','_clean_shot',None,'clean_detected_regions'),
           ('owned_auto_ingest.py','process',None,'vet_production_shot'),
           ('visual_clean_batch.py','run',None,'vet_production_shot'),
           ('warehouse_review.py','review',None,'vet_production_shot'),
           ('visual_index.py','local_visual_catalog',None,'discover_owned'),
           ('visual_index.py','local_visual_catalog',None,'is_library_footage'),
           ('v2_batches.py','handoff','delivery','handoff'),
           ('script_pipeline.py','step','v2_batches','create_batch'),
           ('script_pipeline.py','step','v2_batches','render'),
           ('script_pipeline.py','step','v2_batches','handoff'),
           ('script_pipeline.py','status',None,'abandonment_attention'),
           ('inbox_copy.py','prepare',None,'current_copy'),
           ('inbox_copy.py','current_copy','publish_text','validate'),
           ('inbox_copy.py','generate_copy','publish_text','unattended'),
           ('publish_text.py','create',None,'bind'),
           ('publish_text.py','create',None,'open_writer'),
           ('studio.py','execute',None,'open_writer'),
           ('studio.py','dispatch','writing_jobs','defer'),
           ('studio.py','execute',None,'queue_generated'),
           ('feishu_studio.py','dispatch','review','sync'),
           ('feishu_studio.py','queue_generated','review','enqueue'),
           ('feishu_studio.py','callbacks','v2_batches','decide'),
           ('feishu_studio.py','withdraw_variant','pipeline','abandon'),
           ('feishu_review.py','_sync_impl',None,'_sync_abandonments'),
           ('v2_batches.py','approved',None,'require_not_abandoned'),
           ('v2_batches.py','render_one',None,'require_not_abandoned'),
           ('feishu_studio.py','callbacks',None,'withdraw_variant'),
           ('feishu_review.py','_sync_impl',None,'review_action'),
           ('studio.py','execute',None,'withdraw_variant'),
           ('brand_studio.py','main',None,'open_writer'),
           ('feishu_submission_checks.py','analyze_submission',None,'semantic_duplicate'),
           ('reference_library.py','check_draft',None,'semantic_duplicate'),
           ('reference_library.py','write',None,'generate')]
    for rel,func,owner,callee in edges:
        if rel not in registry.get('registered_modules',[]): continue
        path=content/rel
        try:
            tree=ast.parse(text(path)); funcs=[n for n in ast.walk(tree) if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name==func]
            found=funcs and any(isinstance(n,ast.Call) and ((owner is None and isinstance(n.func,ast.Name) and n.func.id==callee) or
                (owner is not None and isinstance(n.func,ast.Attribute) and n.func.attr==callee and isinstance(n.func.value,ast.Name) and n.func.value.id==owner)) for n in ast.walk(funcs[0]))
            if not found: add('shared_functions','error',path,f'{func} 未调用共享入口 {owner+"." if owner else ""}{callee}')
        except (OSError,SyntaxError) as exc: add('shared_functions','error',path,str(exc))
    retired_shot_checks = {
        'factory_replenish.py':('_yes_all','_no_all','_confirmed_food','_no_three'),
        'network_shots.py':('require_query_match','legacy_question'),
        'factory_product_scope.py':('legacy_automatic_approved','old_food'),
        'shot_cleanup.py':('render_masked','small_blur_boxes'),
    }
    for name, retired in retired_shot_checks.items():
        if name not in registry.get('registered_modules', []): continue
        source_text = text(content/name)
        if any(re.search(r'\b'+symbol+r'\b', source_text) for symbol in retired):
            add('shared_functions','error',content/name,'仍有已停用的画面核对逻辑')
    for name in ('studio.py','v2_batches.py','v2_video.py','visual_index.py'):
        if name not in registry.get('registered_modules',[]): continue
        path=content/name
        try:
            tree=ast.parse(text(path))
            for node in ast.walk(tree):
                if isinstance(node,ast.Constant) and isinstance(node.value,str):
                    if node.value=='manual_binding' or re.search(r'(?i)(?:hyperframes|motion.?canvas|remotion|science_workflow|表头示意\.py)',node.value):
                        add('shared_functions','error',path,f'第 {node.lineno} 行存在混剪手动注入或科普画面入口')
            if name=='v2_video.py':
                render=next(node for node in tree.body if isinstance(node,ast.FunctionDef) and node.name=='render_variant')
                spoken_specs=any(isinstance(node,ast.If) and ast.unparse(node.test)=="kind == 'spoken'"
                    and any(isinstance(statement,ast.Assign) and any(isinstance(target,ast.Name) and target.id=='specs' for target in statement.targets)
                        and ast.unparse(statement.value)=="[{'description': line} for line in lines]" for statement in node.body)
                    for node in render.body)
                if not spoken_specs:
                    add('shared_functions','error',path,'口播出片分镜没有仅以当前口播正文启动自动选镜')
        except (OSError,SyntaxError,StopIteration) as exc: add('shared_functions','error',path,str(exc))
    if 'feishu_studio.py' in registry.get('registered_modules', []):
        path=content/'studio.py'
        try:
            if not rewrite_auto_queue_present(text(path)):
                add('shared_functions','error',path,'同编号重写未进入飞书自动送审候选')
        except (OSError,SyntaxError) as exc: add('shared_functions','error',path,str(exc))
    if 'music_analyze.py' in registry.get('registered_modules', []):
        # Each numbered factory workflow must reach the same selection policy.
        for base in ('WHFactory/project','万物荟/WWHP/factory','万物荟/WWHP/run/factory'):
            for module,entry in (('episode_production.py','build'),('new_promo_render.py','render')):
                path=root/base/'work/wanwuhui_1125'/module
                try:
                    function=next(node for node in ast.parse(text(path)).body if isinstance(node,ast.FunctionDef) and node.name==entry)
                    if not any(isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=='prepare_new_music' for n in ast.walk(function)):
                        raise ValueError(f'{entry} 未使用共用的新片选曲')
                except (ValueError, StopIteration, OSError, SyntaxError) as exc:
                    add('shared_functions','error',path,'工厂新片音乐入口不同步：'+str(exc))
    # Detect concrete drift patterns; pending rules remain visible, never reported as passed.
    scans=[('hardcoded_music',content/'v2_video.py',r'approved_library_tracks\s*\[\s*["\']01["\']\s*\]','固定第 01 首配乐'),
           ('hardcoded_layout',content/'v2_video.py',r'(?i)(?:font_?size|fontsize)\s*[=:]\s*\d+','硬编码字号'),
           ('publishing_limits',source/'Services/Publishing/PublishingDb.cs',r'(?:Stage\s*==\s*"new"\s*\?\s*2\s*:\s*3|GapMinutes\s*\{[^}]*\}\s*=\s*180)','旧发布配额或间隔'),
           ('publishing_limits',source/'Services/Publishing/PublishScheduler.cs',r'连续七天内最多发布两条同批次','旧同批次发布限制')]
    # New factory films discover music in the shared directory. A receipt for an
    # already rendered film can still refer to its original soundtrack.
    rules=root/'WHFactory/project/work/wanwuhui_1125/制作规则.json'
    if rules.is_file():
        try:
            authority_music=json.loads(text(rules))['music']
            if 'bgm_delta_db' in authority_music:
                add('hardcoded_music','error',rules,'权威规则仍含旧配乐固定增益')
            for field in ('speaking_margin_target_db','speaking_margin_tolerance_db'):
                if not isinstance(authority_music.get(field),(int,float)) or isinstance(authority_music[field],bool):
                    add('hardcoded_music','error',rules,'权威混音规则缺失有效字段：'+field)
            library=Path(authority_music['library_root'])
            if (library.resolve()!=Path(str(runtime_path('bgm'))).resolve() or
                    set(authority_music['extensions'])!={'.mp3','.m4a'} or 'approved_library_tracks' in authority_music):
                add('hardcoded_music','error',rules,'配乐须动态读取配乐/bgm 中的 MP3 和 M4A')
            tracks={p.name for p in library.iterdir() if p.is_file() and p.suffix.lower() in ('.mp3','.m4a')}
            for path in (content/'v2_video.py', content/'render.py', content/'v2_batches.py', content/'music_rotation.py', root/'WHFactory/project/work/wanwuhui_1125/mixcut_adapter.py'):
                if path.is_file():
                    script=text(path)
                    if '剪映音乐' in script or 'approved_library_tracks' in script:
                        add('hardcoded_music','error',path,'生产入口仍在使用退役配乐库')
                    for track in tracks:
                        if track in script: add('hardcoded_music','error',path,'硬编码已登记配乐文件：'+track)
        except (OSError, KeyError, ValueError, TypeError) as e: add('hardcoded_music','error',rules,'配乐来源无法读取：'+str(e))
    # The two older factory trees retain their own assets, but must not retain
    # an independently editable music balance or bypass the authority reader.
    for base in (root/'万物荟/WWHP/factory/work/wanwuhui_1125', root/'万物荟/WWHP/run/factory/work/wanwuhui_1125'):
        if not base.exists(): continue
        local_rules=base/'制作规则.json'
        try:
            music=json.loads(text(local_rules))['music']
            stale={'bgm_delta_db','speaking_margin_target_db','speaking_margin_tolerance_db'} & music.keys()
            if stale: add('hardcoded_music','error',local_rules,'旧目录重复定义混音字段：'+', '.join(sorted(stale)))
            helper=base/'music_authority.py'
            if not helper.is_file() or 'WHFactory/project/work/wanwuhui_1125/' not in text(helper):
                add('hardcoded_music','error',helper,'旧目录缺少权威混音规则读取入口')
            for name in ('episode_production.py','promo_balance.py','voice_tempo.py'):
                path=base/name
                if not path.is_file() or 'music_balance()' not in text(path):
                    add('hardcoded_music','error',path,'混音入口未读取权威人声配乐差值')
                elif re.search(r"music_rule\s*\[\s*['\"]bgm_delta_db['\"]\s*\]",text(path)):
                    add('hardcoded_music','error',path,'旧配乐增益仍可独立定音量')
                if path.is_file() and 'master_stems(' not in text(path):
                    add('hardcoded_music','error',path,'混音入口未调用权威母带')
            legacy_sound=base/'sound.py'
            if legacy_sound.is_file() and 'master_stems(' not in text(legacy_sound):
                add('hardcoded_music','error',legacy_sound,'历史 sound 入口未调用权威母带')
        except (OSError,KeyError,ValueError,TypeError) as exc:
            add('hardcoded_music','error',local_rules,'旧目录混音规则不可核查：'+str(exc))
    for check,path,pattern,description in scans:
        if path.is_file() and re.search(pattern,text(path)): add(check,'error',path,description)
    # Compare the active workspace with source resources, installed CLI and runtime sidecars.
    source_brand=source/'Resources/Brand'
    for path in sorted(content.iterdir()):
        if path.suffix not in ('.py','.json','.cjs') or path.name.startswith('test_') or path.name.endswith('_test.py'): continue
        candidate=source_brand/path.name
        if not candidate.is_file() or digest(path)!=digest(candidate):
            add('installed_resources','error',candidate,'源码资源缺失或与活动工作区不一致：'+path.name)

    project_root=root/'WHFactory/project/work/mixcut-windows-main'
    harness=project_root/'agent-harness/cli_anything/mixcut'
    if 'fixed_douyin.py' in registry.get('registered_modules',[]):
        prototype_source=project_root/'tools/content-prototypes'
        for name in ('search_batch.py','keyword_fetch.py','search_douyin.py','split_shots.py'):
            authoritative=prototype_source/name
            for folder in (install,bridge.parent):
                copy=folder/'Resources/Brand/content_prototypes'/name
                if not authoritative.is_file() or not copy.is_file() or digest(authoritative)!=digest(copy):
                    add('installed_resources','error',copy,'素材采集入口不同步：'+name)
    cli_modules={p.name for p in harness.glob('*.py') if p.name!='__init__.py'}
    missing_cli=cli_modules-set(registry.get('registered_cli',[]))
    if missing_cli: add('manifest','error',manifest,'CLI 新增模块未登记：'+', '.join(sorted(missing_cli)))
    sidecar=project_root/'sidecar'
    if sidecar.is_dir() and project.is_file():
        packaged_names={n for n in re.findall(r'\.\.\\\.\.\\sidecar\\([^;"*]+)',text(project))
                        if re.fullmatch(r'[^\\/:*?]+\.(?:py|ps1)',n)}
        undeclared=packaged_names-set(registry.get('registered_sidecar',[]))
        if undeclared: add('manifest','error',manifest,'发布 sidecar 模块未登记：'+', '.join(sorted(undeclared)))
    for name in registry.get('registered_sidecar',[]):
        canonical=sidecar/name; packaged=install/'sidecar'/name
        if not canonical.is_file() or not packaged.is_file() or digest(canonical)!=digest(packaged):
            add('installed_resources','error',packaged,'发布 sidecar 包与活动源码不一致：'+name)
    if registry.get('registered_sidecar'):
        base=actual_root/'sidecar'
        pointer=base/'current.txt'
        try:
            release=text(pointer).strip()
            if not re.fullmatch(r'[0-9a-f]{16}',release): raise ValueError('sidecar 版本指针无效')
            check_physical(base/'releases'/release)
            for name in registry['registered_sidecar']:
                if name=='setup.ps1': continue
                local=base/'releases'/release/name; canonical=sidecar/name
                if not local.is_file() or not canonical.is_file() or digest(local)!=digest(canonical):
                    add('installed_resources','error',local,'运行中的发布 sidecar 与源码不一致：'+name)
        except (OSError,ValueError) as exc: add('installed_resources','error',pointer,'无法核验运行中的发布 sidecar：'+str(exc))

    if registry.get('registered_cli'):
        cli_python=root/'CLI-Anything/.venv/Scripts/python.exe'
        try:
            command='import importlib.util; print(importlib.util.find_spec("cli_anything.mixcut.mixcut_cli").origin)'
            output=subprocess.check_output([str(cli_python),'-c',command],encoding='utf8',timeout=15,
                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)).strip().splitlines()[-1]
            installed_cli=Path(output).parent
            for name in registry['registered_cli']:
                a=harness/name; b=installed_cli/name
                if not a.is_file() or not b.is_file() or digest(a)!=digest(b):
                    add('installed_resources','error',b,'已安装 CLI 与活动源码不一致：'+name)
        except (OSError,subprocess.SubprocessError,IndexError) as exc:
            add('installed_resources','error',cli_python,'无法定位已安装的 CLI：'+str(exc))
        bridge_source=project_root/'src/MixCut.CliBridge/bin/Release/net8.0-windows'
        entry=harness/'mixcut_cli.py'
        match=re.search(r'cli-bridge-v[0-9]+', text(entry)) if entry.is_file() else None
        bridge_override=os.environ.get('MIXCUT_CLI_BRIDGE')
        bridge_install=Path(bridge_override).parent if bridge_override else install/(match.group(0) if match else 'cli-bridge')
        for file in sorted(content.iterdir()):
            if not file.is_file() or file.suffix not in ('.py','.cjs','.json') or file.name.startswith('test_') or file.name.endswith('_test.py'):
                continue
            target=bridge_install/'Resources/Brand'/file.name
            if not target.is_file() or digest(target)!=digest(file):
                add('installed_resources','error',target,'CLI 随附的制片模块与当前工作区不一致：'+file.name)
        canonical_delivery=content.parent/'delivery.py'
        for target in (source/'Resources/delivery.py',install/'Resources/delivery.py',bridge_install/'Resources/delivery.py'):
            if not target.is_file() or not canonical_delivery.is_file() or digest(canonical_delivery)!=digest(target):
                add('installed_resources','error',target,'科普与工厂交付入口和活动工作区不一致')
        for name in ('MixCut.CliBridge.exe','MixCut.CliBridge.dll'):
            a=bridge_source/name; b=bridge_install/name
            if not a.is_file() or not b.is_file() or digest(a)!=digest(b):
                add('installed_resources','error',b,'安装 CLI bridge 与 Release 构建不一致：'+name)

    # Restrict scans to live code; do not classify historical migrations, notes or backups as active configuration.
    active=list(content.glob('*.py'))+list((project_root/'src/MixCut/Services/Publishing').glob('*.cs'))
    views=project_root/'src/MixCut/Views'
    for pattern in ('Publish*.xaml','Publish*.cs','Account*.xaml','Account*.cs','ContentProductionView*.xaml','ContentProductionView*.cs'):
        active+=list(views.glob(pattern))
    active+=[project_root/'src/MixCut.CliBridge/Program.cs',root/'万物荟/WWHP/wwh.cmd']
    active+=list((root/'万物荟/WWHP/scripts').glob('*.py'))
    active+=list(harness.glob('*.py'))+[root/'WHFactory/project/work/wanwuhui_1125/mixcut_adapter.py',root/'WHFactory/project/work/wanwuhui_1125/brand_preview.py']
    active=[p for p in active if p.is_file() and not p.name.startswith('test_') and p.name not in ('check_sync.py','voice_qc.py')]
    old_limit=re.compile(r'Stage\s*==\s*["\']new["\']\s*\?\s*2\s*:\s*3|GapMinutes\s*(?:\{[^}]*\})?\s*=\s*180|白号.{0,12}2\s*条|老号.{0,12}3\s*条|连续七天内最多发布两条同批次|同一账号当天已有同批次|不占每日配额|["\']quota["\']\s*:\s*50|\bquota\s*\(\s*db\s*,')
    layout=re.compile(r'(?i)(?:["\'](?:title_px|intro_caption_px|body_caption_px|caption_font_size|font_size)["\']\s*\]?\s*[:=]\s*|\b(?:caption_font_size|title_px|intro_caption_px|body_caption_px)\s*=\s*|\bfontsize\s*=\s*)[0-9]+')
    for path in active:
        for number,line in enumerate(text(path).splitlines(),1):
            stripped=line.strip()
            if stripped.startswith(('#','//','<!--','*')): continue
            if any(old in line.casefold() for old in OLD_IDS): add('old_voice','error',path,f'活动入口第 {number} 行含旧音色编号')
            if old_limit.search(line): add('publishing_limits','error',path,f'活动入口第 {number} 行含旧发布限制')
            if path.suffix=='.py' and layout.search(line): add('hardcoded_layout','error',path,f'活动入口第 {number} 行硬编码成片字号')
    queue=source/'Services/Publishing/PublishQueue.cs'
    if queue.is_file():
        body=text(queue)
        match=re.search(r'(?:PlanOutboxDraftsAsync|PlanAutomaticAsync)[\s\S]{0,9000}?ApplyPlanAsync\(',body)
        if match and re.search(r'AddDays\s*\(\s*[67]\s*\)',match.group()):
            add('publishing_limits','error',queue,'自动排期仍限定七天')

    voice_registry=runtime_path('voice_registry')
    if voice_registry.is_file():
        try:
            registered=json.loads(text(voice_registry))
            for name in ('杨平','真真'):
                voice=registered[name]
                if voice.get('engine')!='cosyvoice-cli' or not voice.get('version') or not isinstance(voice.get('tempo'), (float,int)) or voice['tempo']<=0:
                    raise ValueError(f'{name} 音色登记缺少当前引擎、版本或语速')
                for field,hash_field in (('voice_file','voice_sha256'),('base_model','base_model_sha256')):
                    asset=runtime_path('voice_root')/voice[field]
                    if not asset.is_file(): add('old_voice','error',asset,f'{name} 登记文件缺失')
                    elif (field=='voice_file' or full) and digest(asset)!=voice[hash_field]:
                        add('old_voice','error',asset,f'{name} 登记文件 SHA 不符')
        except (KeyError,ValueError,TypeError,OSError) as exc: add('old_voice','error',voice_registry,'音色登记无效：'+str(exc))
    live_docs=[root/'WHFactory/project/AGENTS.md',root/'万物荟/WWHP/AGENTS.md',root/'万物荟/WWHP/factory/AGENTS.md',
        project_root/'docs/工厂音色版本路由.md',project_root/'docs/品牌语流保护.md',
        root/'万物荟/WWHP/factory/work/wanwuhui_1125/制作规则.json',root/'万物荟/WWHP/run/factory/work/wanwuhui_1125/制作规则.json']
    live_docs+=list((root/'万物荟/WWHP/factory/work/wanwuhui_1125').glob('*.py'))
    live_docs+=list((root/'万物荟/WWHP/run/factory/work/wanwuhui_1125').glob('*.py'))
    live_docs += [root/'WHFactory/project/work/wanwuhui_1125/new/record_zhenzhen.py',
        root/'万物荟/WWHP/factory/work/wanwuhui_1125/new/record_zhenzhen.py',
        root/'万物荟/WWHP/run/factory/work/wanwuhui_1125/new/record_zhenzhen.py']
    portable=root/'WHFactory/project/work/migration_factory'
    live_docs += [root/'WHFactory/README-新机使用.md', portable/'README-新机使用.md',
        portable/'project-handoff.txt', portable/'check_release.py',
        portable/'voice/配音离线迁移说明.md', portable/'voice/portable_voice.py',
        portable/'voice/prepare-voice.ps1', portable/'voice/capture_voice.py',
        portable/'runtime/run.py', portable/'runtime/prepare.py', portable/'restore.py', root/'WHFactory/tools/restore.py']
    for path in live_docs:
        if path.is_file():
            for number,line in enumerate(text(path).splitlines(),1):
                if any(old in line.casefold() for old in OLD_IDS):
                    add('old_voice','error',path,f'活动规则或入口第 {number} 行含旧音色编号')
    return {'ok':not any(i['severity']=='error' for i in results),'issues':results,'pending':sum(i['severity']=='pending' for i in results),'science_factory_baseline_files':protected,'scope':'检查活动入口、资源与登记规则；不扫描历史归档或旧音色备份，静态规则不能穷尽所有语义漂移。'}

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--root',type=Path,default=DEFAULT_ROOT);parser.add_argument('--install',type=Path);parser.add_argument('--build',type=Path);parser.add_argument('--json',action='store_true');parser.add_argument('--full',action='store_true',help='额外读取并校验基础模型 SHA'); args=parser.parse_args()
    result=audit(args.root,args.install,args.build,full=args.full)
    if args.json: print(json.dumps(result,ensure_ascii=False))
    else:
        for item in result['issues']: print(f"[{item['severity']}] {item['message']} ({item['path']})")
        print('同步检查通过' if result['ok'] else '同步检查发现问题')
    return 0 if result['ok'] else 1
if __name__=='__main__': raise SystemExit(main())
