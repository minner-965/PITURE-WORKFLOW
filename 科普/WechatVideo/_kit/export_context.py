"""Export project conversations visible to the user, their attachments, and project memory."""
import base64
import hashlib
import json
import re
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

from build_payload import ROOT, HOME, ROAM, READY, SCOPE, redact

def dump(path, value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2),'utf8')

def copy(src, dst):
    dst.parent.mkdir(parents=True,exist_ok=True)
    shutil.copy2(src,dst)

def project_chats(out):
    memory=HOME/'.codex'
    titles={}
    for line in (memory/'session_index.jsonl').read_text('utf8').splitlines():
        row=json.loads(line)
        titles[row['id']]=row.get('thread_name',row['id'])
    timeline=[]; index=[]; linked_images=set()
    for log in sorted((memory/'sessions').rglob('*.jsonl')):
        with log.open(encoding='utf8') as file:
            header=json.loads(next(file))['payload']
            cwd=str(header.get('cwd','')).removeprefix('\\\\?\\')
            ident=header.get('id','')
            if Path(cwd)!=ROOT and ident!='01a21737-9a4b-7303-a910-ea68d5c8d98d': continue
            title=titles.get(ident,ident)
            # The separate voice-cloning conversation supplies the approved reference and model choice.
            entries=[]; attachments=[]; side_messages=[]
            for line in file:
                record=json.loads(line)
                p=record.get('payload',{})
                stamp=record.get('timestamp','')
                if record['type']=='event_msg' and p.get('item',{}).get('type')=='UserMessage':
                    it=p['item']
                    text=''.join(b.get('text','') for b in it.get('content',[]) if b.get('type')=='text')
                    if text.strip(): side_messages.append((stamp,text))
                    continue
                if record['type']!='response_item' or p.get('type')!='message': continue
                role=p.get('role')
                if role not in ('user','assistant') or (role=='assistant' and p.get('phase') not in ('commentary','final_answer','final')): continue
                text=''.join(b.get('text','') for b in p.get('content',[]) if b.get('type') in ('input_text','output_text'))
                if text.startswith(('# AGENTS.md instructions','<environment_context>','<permissions instructions>')): continue
                image_refs=[]
                for b in p.get('content',[]):
                    url=b.get('image_url','')
                    if role=='user' and isinstance(url,str) and url.startswith('data:image/'):
                        pre,content=url.split(',',1); data=base64.b64decode(content)
                        fmt=pre.split('/')[1].split(';')[0].replace('jpeg','jpg')
                        name=hashlib.sha256(data).hexdigest()[:20]+'.'+fmt
                        d=out/'context/attachments'/name
                        d.parent.mkdir(parents=True,exist_ok=True)
                        if not d.exists():d.write_bytes(data)
                        image_refs.append(name);linked_images.add(name)
                if text.strip() or image_refs:
                    entries.append(dict(time=stamp,role=role,phase=p.get('phase'),text=redact(text),attachments=image_refs))
                    attachments.extend(image_refs)
            # Some user messages interrupted a turn or arrived asynchronously; recover UI-only items too.
            existing={e['text'].strip() for e in entries if e['role']=='user'}
            for stamp,msg in side_messages:
                msg=redact(msg).strip()
                if msg and msg not in existing and not any(msg in old for old in existing):
                    entries.append(dict(time=stamp,role='user',phase=None,text=msg,attachments=[]))
                    existing.add(msg)
            entries.sort(key=lambda row:row['time'])
            filename=ident+'.md'
            pages=['# '+title,'',f'会话编号 {ident}。时间为 UTC。','']
            for i,e in enumerate(entries,1):
                speaker='用户' if e['role']=='user' else ('Codex 答复' if e['phase'] in ('final_answer','final') else 'Codex 进度')
                pages.extend([f"## {i:03d}　{speaker}　{e['time']}",'',e['text'],''])
                for f in e['attachments']:pages.extend([f'![原消息附件](../attachments/{f})',''])
                if e['role']=='user': timeline.append(dict(thread=ident,**e))
            target=out/'context/chats'/filename
            target.parent.mkdir(parents=True,exist_ok=True);target.write_text('\n'.join(pages),'utf8')
            index.append(dict(thread=ident,name=title,file='chats/'+filename,messages=len(entries),
                              user=sum(e['role']=='user' for e in entries),attachments=len(set(attachments)),
                              scope='本项目' if Path(cwd)==ROOT else '本系列新版杨平配音'))
            gen=memory/'generated_images'/ident
            if gen.is_dir():
                shutil.copytree(gen,out/'context/generated_images'/ident,dirs_exist_ok=True)
    dump(out/'context/会话索引.json',index)
    dump(out/'context/用户修改时间线.json',sorted(timeline,key=lambda e:e['time']))
    return index

def project_memories(out):
    mem=HOME/'.codex/memories_v2'
    for f in (mem/'extensions/ad_hoc/notes').glob('*.md'):
        if any(k in f.name for k in ('-wechat','-yangping','-chatterbox','-clone-fidelity')):
            copy(f,out/'context/memory/notes'/f.name)
    for f in (mem/'rollout_summaries').glob('*.md'):
        if any(k in f.name for k in ('wechat','portable_science','chatterbox','company_lan_material','mixed_video_copy')):
            copy(f,out/'context/memory/rollout_summaries'/f.name)
    content=(mem/'memory_summary.md').read_text('utf-8-sig')
    sections=re.split(r'(?m)(?=^### )',content)
    selected=[s.strip() for s in sections if s.startswith('### ') and any(k in s.splitlines()[0].lower() for k in ('wechat','writing','shared material'))]
    if selected:(out/'context/memory/项目记忆摘录.md').write_text('# 公众号视频项目记忆\n\n'+'\n\n'.join(selected)+'\n','utf8')

def voice_and_inputs(out):
    # The current voice is an external WWHP dependency, not a VoiceStudio role.
    copy(ROOT/'_kit/current-voice-dependency.json',out/'current-voice-dependency.json')
    for i in range(1,4):
        src=HOME/'Desktop/新建文件夹'/f'{i}.mp4';copy(src,out/'context/reference-videos'/src.name)
    for i in (1,2):
        src=HOME/'Desktop'/f'{i}.PNG'
        if src.is_file():copy(src,out/'context/attachments'/src.name)
    skill=HOME/'AppData/Local/Temp/SKILL (1).md'
    if skill.is_file():copy(skill,out/'context/用户原始万物荟文案SKILL.md')

def main(out):
    out.mkdir(parents=True,exist_ok=True)
    chats=project_chats(out)
    project_memories(out);voice_and_inputs(out)
    queue=json.loads((SCOPE/'公众号制作队列.json').read_text('utf8'))
    kept=[];candidates=[]
    for account,batch in queue.items():
        for row in batch['文章']:
            if row.get('成片'):
                ep=SCOPE/(('white' if account=='跨境白皮书' else 'inspection')+f"-{row['序号']:03}")
                job=json.loads((ep/'delivery.json').read_text('utf8'));file=Path(job['file'])
                if not file.is_file():
                    sys.path.insert(0,str(SCOPE))
                    from voice_profile import archived_delivery
                    file=archived_delivery(ep)
                    if not file:raise ValueError('保留成片不存在或正式交付哈希不符：'+ep.name)
                with file.open('rb') as fp: digest=hashlib.file_digest(fp,'sha256').hexdigest()
                location=file.relative_to(ROOT).as_posix() if file.is_relative_to(ROOT) else str(file)
                kept.append(dict(episode=ep.name,path=location,bytes=file.stat().st_size,sha256=digest))
        row=next((r for r in batch['文章'] if not r.get('成片') and r['状态'] not in ('付费跳过','初版已清理')),None)
        if row:candidates.append([row['日期'],row.get('时间',''),account,row['序号'],row['标题']])
    dump(out/'snapshot.json',dict(captured=datetime.now().astimezone().isoformat(),sourceRoot=str(ROOT),sourceMaterial=RULES_PATH(),
         sourceLegacy=str(ROOT.parent/'开场配音修订/work'),sourceRuntime=str(HOME/'.cache/codex-runtimes/codex-primary-runtime/dependencies'),
         currentVoiceDependency='current-voice-dependency.json',
         kept=kept,next=min(candidates),articleCount=sum(b['记录数'] for b in queue.values()),chats=chats))
    print('Context exported',[(v['name'],v['messages']) for v in chats],len(kept),'deliveries.')

def RULES_PATH():
    return json.loads((SCOPE/'制作规则.json').read_text('utf8'))['素材']['共享目录']

if __name__=='__main__':main(Path(sys.argv[1]))
