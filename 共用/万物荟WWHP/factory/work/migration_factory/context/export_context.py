"""Snapshot only the human-visible messages and project production history."""
import argparse
import base64
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[2]
CODEX = Path.home() / '.codex'
MAIN = '01a20691-0640-7dc1-af20-6e2cf62424c8'
REQUEST = '把我这个项目打包内容要全部'
GUIDE_HEADER = '# 万物荟工厂宣传口播的制作规则'
NOTE_FILTER = re.compile(r'(?:factory|clone-fidelity|wanwuhui|yangping-(?:dual11|approved|high-fidelity)|zhenzhen-shorter)')
SECRET = re.compile(r'\b(?:sk-(?:proj-)?[a-zA-Z0-9_\-]{24,}|gh[pousr]_[A-Za-z0-9_]{25,}|github_pat_[A-Za-z0-9_]{30,}|hf_[A-Za-z0-9]{28,}|xox[baprs]-[A-Za-z0-9-]{20,})\b')


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n', encoding='utf8')


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def norm(path):
    return str(Path(str(path).removeprefix('\\\\?\\'))).casefold()


def relative(path, root):
    try:
        return Path(str(path).removeprefix('\\\\?\\')).relative_to(root).as_posix()
    except ValueError:
        return None


def read_lines(path):
    with path.open(encoding='utf-8-sig') as f:
        for line in f:
            # The currently open session is append-only. Read up to the
            # selected request even if a later trailing write is in progress.
            if line.endswith('\n'):
                yield json.loads(line)


def local_time(stamp):
    return datetime.fromisoformat(stamp.replace('Z','+00:00')).astimezone().isoformat(timespec='seconds')


def message_text(item):
    return '\n'.join(c['text'] for c in item.get('content',[]) if
                   isinstance(c,dict) and c.get('type') in ('output_text','input_text') and 'text' in c)


def list_sessions():
    files = []
    for base in ('sessions', 'archived_sessions'):
        for path in sorted((CODEX/base).rglob('*.jsonl')):
            first = next(read_lines(path), None)
            if first and first['type']=='session_meta':
                meta=first['payload']
                if norm(meta.get('cwd',''))==norm(PROJECT):
                    files.append((meta,path))
    main = next(p for meta,p in files if meta['id']==MAIN)
    for event in read_lines(main):
        item=event.get('payload',{})
        if item.get('role')=='user' and message_text(item).lstrip().startswith(REQUEST):
            return files,event['timestamp']
    raise ValueError('未找到迁移请求的时间点')


def redact(text):
    return SECRET.sub('[凭据已隐去]',text)


def stage_rule(text, rules):
    if GUIDE_HEADER not in text:
        return
    rule = text[text.index(GUIDE_HEADER):].split('</INSTRUCTIONS>')[0].strip()+'\n'
    digest = hashlib.sha256(rule.encode()).hexdigest()
    if digest not in rules:
        path = HERE/'规则沿革'/('生产规则-'+digest[:12]+'.md')
        path.parent.mkdir(exist_ok=True)
        path.write_text(rule,encoding='utf8',newline='\n')
        rules[digest]=path.relative_to(HERE).as_posix()


def attachments(text, parts, table):
    mentioned = re.findall(r'^## (.+?): ([A-Za-z]:[/\\].+?)\s*$', text, re.M)
    images=[p for p in parts if p.get('type')=='input_image' and p.get('image_url','').startswith('data:')]
    for name, src in mentioned:
        if name in table:
            continue
        origin = Path(src)
        target=None
        data=None
        if name.lower().endswith(('.png','.jpg','.jpeg')) and images:
            data=base64.b64decode(images.pop(0)['image_url'].split(',',1)[1],validate=True)
        if relative(origin,Path('E:/素材共享')) is not None:
            target='media/shared/'+relative(origin,Path('E:/素材共享'))
        elif name.endswith(('.mp3','.mp4')) and origin.is_file():
            target='voice-assets/references/'+name
        if data is not None and (not origin.is_file() or sha(origin)!=hashlib.sha256(data).hexdigest()):
            # Desktop/1.PNG was overwritten later. Recover the image attached
            # to the actual message. Omit the unrelated, later desktop file.
            saved=HERE/'原始消息附件'/name
            saved.parent.mkdir(exist_ok=True)
            saved.write_bytes(data)
            target='project/work/migration_factory/context/'+saved.relative_to(HERE).as_posix()
            origin=saved
        if target is None and origin.is_file():
            target='context-assets/'+name
        table[name]=dict(filename=name, original_path=src, package_path=target,
                         bytes=origin.stat().st_size if origin.is_file() else None,
                         sha256=sha(origin) if origin.is_file() else None,
                         status='已归档' if target else '旧杨平来源已按用户先前指示清理')


def operation(item):
    kind=item.get('type')
    allow={'CommandExecution','FileChange','ImageView','CollabAgentToolCall','McpToolCall','Extension'}
    if kind not in allow:
        return None
    op={'type':kind}
    if item.get('status') is not None:
        op['status']=item['status']
    if kind=='CommandExecution':
        op['exit_code']=item.get('exit_code')
        if item.get('duration') is not None:
            op['duration']=item['duration']
    elif kind=='FileChange':
        op['project_files']=[rel for path in item.get('changes',{}) if (rel:=relative(path,PROJECT)) is not None]
    elif kind=='ImageView':
        rel=relative(item.get('path',''),PROJECT)
        if rel:
            op['project_file']=rel
    elif kind in ('McpToolCall','CollabAgentToolCall'):
        op['tool']=item.get('tool')
    elif kind=='Extension':
        op['kind']=item.get('kind')
    return op


def export_thread(meta, file, cutoff, rule_versions, references):
    src=meta.get('source',{})
    branch = src.get('subagent',{}).get('thread_spawn',{}) if isinstance(src,dict) else {}
    label = branch.get('agent_path') or ('主对话' if meta['id']==MAIN else '侧聊')
    section = '制作协作' if branch else '对话'
    basename = HERE/section/meta['id']
    basename.parent.mkdir(exist_ok=True)
    records, actions, rules = [], [], []
    for event in read_lines(file):
        if event['timestamp']>cutoff:
            break
        p=event.get('payload',{})
        t=event['type']
        if t=='event_msg' and p.get('type')=='item_completed':
            entry=operation(p.get('item',{}))
            if entry is not None:
                actions.append(dict(at=event['timestamp'],**entry))
        if t!='response_item' or p.get('type')!='message' or p.get('role') not in ('user','assistant'):
            continue
        content=message_text(p)
        line=content.lstrip()
        if line.startswith('# AGENTS.md instructions'):
            stage_rule(content,rule_versions)
            if GUIDE_HEADER in content:
                rule=content[content.index(GUIDE_HEADER):].split('</INSTRUCTIONS>')[0].strip()+'\n'
                rules.append(dict(at=event['timestamp'],file=rule_versions[hashlib.sha256(rule.encode()).hexdigest()]))
            continue
        if not line or line.startswith(('<environment_context>','Side conversation boundary.')):
            continue
        if p['role']=='user':
            attachments(content,p.get('content',[]),references)
        row=dict(at=event['timestamp'],role=p['role'],text=redact(content))
        if p.get('phase'):
            row['phase']=p['phase']
        records.append(row)
    # Short-lived packaging agents all start after the migration request.
    if not records and meta.get('timestamp','')>cutoff:
        return None
    with basename.with_suffix('.jsonl').open('w',encoding='utf8') as f:
        for row in records:
            f.write(json.dumps(row,ensure_ascii=False)+'\n')
    if not branch:
        lines=['# '+label, '', '历史原话，旧机路径与当时的版本状态均按原消息保留。','']
        for row in records:
            role='用户' if row['role']=='user' else 'Codex'
            lines.extend([f"## {local_time(row['at'])}　{role}",'',row['text'].rstrip(),''])
        basename.with_suffix('.md').write_text('\n'.join(lines)+'\n',encoding='utf8')
    if actions:
        with basename.with_suffix('.events.jsonl').open('w',encoding='utf8') as f:
            for row in actions:
                f.write(json.dumps(row,ensure_ascii=False)+'\n')
    return dict(id=meta['id'],label=label,parent=branch.get('parent_thread_id'),file=basename.with_suffix('.jsonl').relative_to(HERE).as_posix(),
                counts=dict(Counter(i['role'] for i in records)),events=len(actions),applied_rule_versions=rules)


def save_memories():
    mem=CODEX/'memories_v2'
    notes=mem/'extensions/ad_hoc/notes'
    dest=HERE/'项目记忆'
    chosen=[p for p in notes.glob('*.md') if NOTE_FILTER.search(p.name) and 'wechat' not in p.name]
    summary_names=('factory_promos_audio_caption_preferences','three_promos_narration_speed','voicestudio_zhenzhen_voice_clone_audition')
    chosen.extend(p for p in (mem/'rollout_summaries').glob('*.md') if any(t in p.name for t in summary_names))
    manifest=[]
    for src in sorted(chosen):
        path=dest/src.relative_to(mem)
        path.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(src,path)
        manifest.append(dict(source=src.relative_to(mem).as_posix(),sha256=sha(path)))
    full=(mem/'memory_summary.md').read_text('utf8')
    factory=re.search(r'(?ms)^### 万物荟 factory promotional edits\s*\n.*?(?=^### |\Z)',full)
    if factory:
        (dest/'工厂宣传记忆汇总摘录.md').write_text(factory.group().strip()+'\n',encoding='utf8')
    return manifest


def build():
    files,cutoff=list_sessions()
    rules,refs={},{}
    index=[]
    for meta,path in files:
        if meta.get('timestamp','')>cutoff:
            continue
        record=export_thread(meta,path,cutoff,rules,refs)
        if record is not None:
            index.append(record)
    notes=save_memories()
    dump(HERE/'附件索引.json',list(refs.values()))
    dump(HERE/'context-map.json',[dict(source=a['original_path'],dest=a['package_path']) for a in refs.values()
                                  if (a.get('package_path') or '').startswith('context-assets/')])
    dump(HERE/'索引.json',dict(snapshot_cutoff=cutoff,snapshot_local=local_time(cutoff),main=MAIN,
                           sessions=index,memories=notes,rule_versions=rules))
    totals=Counter()
    for row in index:
        totals.update(row['counts'])
    print(json.dumps(dict(sessions=len(index),messages=totals,rules=len(rules),memories=len(notes),
                          events=sum(r['events'] for r in index),attachments=len(refs)),ensure_ascii=False))


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--capture',action='store_true',required=True,help='只在原机从项目相关记录重建归档')
    ap.parse_args()
    build()
