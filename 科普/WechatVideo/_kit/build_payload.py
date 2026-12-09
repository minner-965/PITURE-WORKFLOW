"""Create independently verifiable ZIP64 volumes from this Windows production workspace."""
import argparse
import hashlib
import io
import json
import os
import re
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOME = Path.home()
ROAM = Path(os.environ['APPDATA'])
LOCAL = Path(os.environ['LOCALAPPDATA'])
DEPS = HOME/'.cache/codex-runtimes/codex-primary-runtime/dependencies'
SCOPE = ROOT/'work/account-series/2025-2026'
READY = json.loads((SCOPE/'旁白方案.json').read_text('utf-8-sig'))
RULES = json.loads((SCOPE/'制作规则.json').read_text('utf-8-sig'))
CHUNK = 2**20
MEDIA = {'.jpg','.jpeg','.webp','.png','.gif','.mp4','.mp3','.mov','.mkv','.aac','.m4a',
         '.zip','.7z','.gz','.whl','.woff2','.gguf','.onnx','.tar','.pdf','.npy','.zst'}
PRIVATE_QUERY = re.compile(r'(?i)((?:[?&;]|&amp;|\\u0026)(?:key|exportkey|pass_ticket|wxtokenkey|appmsg_token|access_token|uin|sharer_shareinfo(?:_first)?|x-amz-security-token|x-amz-signature|signature|policy|key-pair-id)=)[^&\s"<>\\#]+')
PRIVATE_HEADER = re.compile(r'(?im)^((?:set-cookie|cookie|authorization|proxy-authorization):)[^\r\n]*')
SECRET_FIELDS = re.compile(r'''(?im)(\b(?:pass_ticket|appmsg_token|wxtokenkey|exportkey|user_uin)\s*[:=]\s*['"])[^'"\r\n]*''')

def redact(text):
    text=PRIVATE_QUERY.sub(r'\1[removed]',text)
    text=PRIVATE_HEADER.sub(r'\1 [removed]',text)
    return SECRET_FIELDS.sub(r'\1[removed]',text)

def sources(group):
    if group=='01-runtime':
        return [(DEPS,'_kit/runtime')]
    if group=='02-project':
        return [(ROOT,'')]
    if group=='03-material':
        return [(Path(RULES['素材']['共享目录']),'_kit/materials')]
    if group=='04-voice':
        # Production depends on the separately installed WWHP factory and the
        # matrix content DB; do not restore obsolete VoiceStudio role seeds.
        dependency=ROOT/'_kit/current-voice-dependency.json'
        registry=ROOT.parent/'万物荟/WWHP/voices/音色登记.json'
        if not registry.is_file():raise FileNotFoundError(registry)
        return [(dependency,'_kit/current-voice-dependency.json'),
                (registry,'_kit/voice-registry-reference.json')]
    if group=='05-apps':
        chrome=Path(os.environ['ProgramFiles'])/'Google/Chrome/Application'
        weixin=Path('D:/Weixin')
        items=[(chrome,'_kit/apps/Chrome'),(weixin,'_kit/apps/Weixin')]
        items.extend((p,'.agents/skills/'+p.name) for p in sorted((HOME/'.codex/skills').iterdir())
                     if p.is_dir() and not p.name.startswith('.') and (p/'SKILL.md').exists()
                     and not (ROOT/'.agents/skills'/p.name).exists())
        return items
    if group=='06-legacy':
        return [(ROOT.parent/'开场配音修订/work','_kit/legacy/Chatterbox/work')]
    if group=='07-handoff':
        return [(ROOT/'_kit','_kit'),(ROOT/'新电脑使用手册.md','新电脑使用手册.md')]
    raise ValueError(group)

def retired_text_weight(path):
    # Exclude both CPU/Vulkan copies; keep the separate VL and vision runtime.
    name=path.name.casefold()
    return name.startswith('qwen3-'+'4b-') and name.endswith('.gguf')


def files(path, dest, group):
    if not path.exists():
        raise FileNotFoundError(path)
    if path.is_file():
        if retired_text_weight(path):return
        yield path,dest
        return
    for folder,dirs,names in os.walk(path):
        base=Path(folder)
        if group=='07-handoff':
            dirs[:]=[d for d in dirs if (base/d) not in (ROOT/'_kit/voice',ROOT/'_kit/apps/VoiceStudio')]
        if group=='02-project' and base==ROOT:
            dirs[:]=[d for d in dirs if d!='_kit']
            names=[n for n in names if n!='新电脑使用手册.md']
        for d in dirs.copy():
            child=base/d
            if child.is_symlink() or child.is_junction():
                raise ValueError(f'需要为目录链接明确指定可携带的实体文件：{child}')
        for name in sorted(names):
            f=base/name
            if retired_text_weight(f):continue
            if group=='07-handoff' and (f.is_relative_to(ROOT/'_kit/voice') or f.is_relative_to(ROOT/'_kit/apps/VoiceStudio')):
                continue
            if group=='07-handoff' and f == ROOT/'_kit/production-updates/editor.py':
                continue
            if group=='07-handoff' and ('__pycache__' in f.parts or f.suffix=='.pyc'):
                continue
            if group=='05-apps' and (f==path/'debug.log' or f.suffix.lower()=='.lnk'):
                continue
            if group=='04-voice' and f.name in ('.runtime-installing','.lock'):
                continue
            yield f,(Path(dest)/f.relative_to(path)).as_posix()

def payload_file(z, source, member, group):
    stat=source.stat()
    info=zipfile.ZipInfo(member,time.localtime(max(315532800,stat.st_mtime))[:6])
    info.compress_type=zipfile.ZIP_STORED if source.suffix.lower() in MEDIA or stat.st_size<48 else zipfile.ZIP_DEFLATED
    info._compresslevel=1
    info.file_size=stat.st_size
    text_type=source.suffix.lower() in ('.html','.headers','.log','.json','.txt','.md','.mjs')
    private=group=='02-project' and text_type and stat.st_size<24*2**20 and not any(d in member.split('/') for d in ('node_modules','pylib','.git'))
    digest=hashlib.sha256()
    size=0
    changed=False
    with source.open('rb') as original:
        inp=original
        if private:
            raw=original.read()
            try:
                cleaned=redact(raw.decode('utf8')).encode('utf8')
            except UnicodeDecodeError:
                cleaned=raw
            changed=cleaned!=raw
            inp=io.BytesIO(cleaned)
        with z.open(info,'w',force_zip64=stat.st_size>=2**31-1) as out:
            while data:=inp.read(CHUNK):
                digest.update(data)
                out.write(data)
                size+=len(data)
    return [member,size,digest.hexdigest(),stat.st_mtime_ns],changed

def build(group,dst):
    dst.mkdir(parents=True,exist_ok=True)
    out=dst/(group+'.zip')
    temp=dst/(group+'.building')
    rows=[]; redactions=[]; seen=set()
    with zipfile.ZipFile(temp,'w',allowZip64=True) as z:
        for path,prefix in sources(group):
            for source,member in files(path,prefix,group):
                if member.casefold() in seen:
                    raise ValueError('Duplicate path '+member)
                seen.add(member.casefold())
                record,redacted=payload_file(z,source,member,group)
                rows.append(record)
                if redacted: redactions.append(member)
        if group=='07-handoff':
            extra=dst.parent/'handoff'
            for source,member in files(extra,'_kit',group):
                if member.casefold() in seen: raise ValueError('Duplicate path '+member)
                rows.append(payload_file(z,source,member,group)[0])
        manifest=''.join(json.dumps(r,ensure_ascii=False,separators=(',',':'))+'\n' for r in rows)
        z.writestr('_kit/manifests/'+group+'.jsonl',manifest.encode('utf8'),compress_type=zipfile.ZIP_DEFLATED,compresslevel=1)
    temp.replace(out)
    with out.open('rb') as f: digest=hashlib.file_digest(f,'sha256').hexdigest()
    entry=dict(file=out.name,count=len(rows),bytes=sum(r[1] for r in rows),zipBytes=out.stat().st_size,sha256=digest,
               manifestSha256=hashlib.sha256(manifest.encode('utf8')).hexdigest(),sanitized=redactions)
    (dst/(group+'.json')).write_text(json.dumps(entry,ensure_ascii=False,indent=2),'utf8')
    print(group,entry['count'],entry['bytes'],entry['zipBytes'],digest,flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('group')
    parser.add_argument('destination',type=Path)
    args=parser.parse_args()
    build(args.group,args.destination)
