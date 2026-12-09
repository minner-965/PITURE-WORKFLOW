"""Choose the series narrator and preserve older approved deliveries."""
import hashlib
import json
from pathlib import Path

scope=Path(__file__).resolve().parent
def read(path):
    return json.loads(path.read_text('utf-8-sig'))

def settings():
    path=scope/'旁白方案.json'
    return read(path) if path.is_file() else {}

def wants_studio(source,config=None):
    cfg=settings() if config is None else config
    return bool(source)

def episode_studio(ep):
    ep=ep.resolve();plan=ep/'plan.json'
    if not plan.is_file():raise ValueError('项目缺少 plan.json')
    if not str(read(plan).get('source','')).strip():raise ValueError('项目缺少原文 source')
    return True

def voice_directory(ep):
    if not episode_studio(ep):
        return ep/'dry'
    folder='voice-studio-'+('zhenzhen' if selected_voice(ep)=='真真' else 'yangping')+'-current'
    if Path(folder).name!=folder or not folder.startswith('voice-studio'):
        raise ValueError('无效的本地录音目录')
    return ep/folder

def playback_directory(ep):
    dry=voice_directory(ep)
    if not episode_studio(ep):
        return dry
    tempo=float(settings().get('narrationTempo',1))
    return dry if tempo==1 else dry/f'tempo-{tempo:g}'

def selected_voice(ep=None):
    import sys
    sys.path.insert(0,str(scope.parents[3]/'矩阵制片/content'))
    from store import configured_voices
    choices=configured_voices()
    if len(choices)==1 or ep is None:return choices[0]
    plan=read(Path(ep)/'plan.json')
    if plan.get('number') is not None:
        return choices[(int(plan['number'])-1)%len(choices)]
    # Four-account and standalone plans use a stable article ID instead of a
    # sequence number. A resumed article keeps the same voice for every take.
    article = plan.get('articleId') or plan.get('source')
    if not article:
        raise ValueError('科普工程缺少用于选取已启用音色的文章标识')
    index = int.from_bytes(hashlib.sha256(str(article).encode('utf8')).digest()[:8], 'big')
    return choices[index % len(choices)]

def signature(config=None, ep=None):
    # The recorded voice/model hashes and configured voice policy invalidate old takes.
    import sys
    root=scope.parents[3]
    sys.path.insert(0,str(root/'矩阵制片/content'))
    from store import configured_voices
    from render import Speech
    from contextlib import ExitStack
    with ExitStack() as stack:
        identity=Speech(stack).voice_identity(selected_voice(ep))
    return hashlib.sha256(json.dumps(identity,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def archived_delivery(ep):
    import sqlite3
    root=scope.parents[3]
    db=root/'矩阵制片/交付记录.sqlite3'
    if not db.is_file():return None
    from contextlib import closing
    with closing(sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True)) as conn:
        row=conn.execute("SELECT name,sha FROM films WHERE channel='article' AND id=?",(Path(ep).name,)).fetchone()
    if not row:return None
    path=root/'矩阵成片/02-公众号科普'/row[0]
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=row[1]:return None
    return path

def accepted(source,proof):
    # Historical deliveries must still agree with their own local voice record.
    for delivery in scope.glob('*/delivery.json'):
        try:
            d=read(delivery)
            if d.get('source')!=source: continue
            ep=delivery.parent; output=Path(d['file'])
            if proof.get('edition',{}).get('selection')=='科普逐篇创作-v1':
                review=read(ep/'创作复核.json'); plan=read(ep/'plan.json'); timing=ep/'timing.json'
                sha=lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
                if not output.is_file() or not output.with_suffix('.srt').is_file(): return False
                if output.name!=proof.get('video') or output.stat().st_size!=proof.get('size'): return False
                if review.get('verification')!='passed' or review.get('filmSHA256')!=sha(output) or proof.get('filmSHA256')!=sha(output): return False
                if plan.get('source')!=source or proof.get('planSHA256')!=sha(ep/'plan.json') or proof.get('srtSHA256')!=sha(output.with_suffix('.srt')) or proof.get('scriptSHA256')!=sha(ep/'口播稿.md'): return False
                for key,name in [('timingSHA256','timing.json'),('directionSHA256','创作方向.json'),('musicPlanSHA256','配乐创作.json'),('musicSHA256','music.wav')]:
                    if review.get(key)!=sha(ep/name): return False
                lines=[line for scene in plan['scenes'] for line in scene['lines']]
                for manifest in ep.glob('*/voice-manifest.json'):
                    voice=read(manifest);takes=voice.get('takes') or []
                    if voice.get('signature')!=proof.get('voiceSignature') or voice.get('provider')!='cosyvoice-cli' or not voice.get('serviceVerified'): continue
                    if [t.get('text') for t in takes]!=lines: continue
                    if all(sha(manifest.parent/f'line_{i}.wav')==take.get('audioSHA256') for i,take in enumerate(takes,1)): return True
                return False
            archived=archived_delivery(ep)
            if archived and (proof.get('voiceSignature') or proof.get('voiceModel')):
                script=(ep/'source-lines.txt').read_text('utf-8-sig').splitlines()
                for manifest in ep.glob('*/voice-manifest.json'):
                    voice=read(manifest)
                    if proof.get('voiceSignature') and voice.get('signature')!=proof['voiceSignature']:continue
                    if proof.get('voiceProfileID') and voice.get('profileID')!=proof['voiceProfileID']:continue
                    if proof.get('voiceProvider') and voice.get('provider')!=proof['voiceProvider']:continue
                    if proof.get('voiceModel') and voice.get('model')!=proof['voiceModel']:continue
                    if [take.get('text') for take in voice.get('takes',[])]==script:return True
                return False
            if not output.is_file() or output.name!=proof.get('video') or output.stat().st_size!=proof.get('size'): return False
            if proof.get('filmSHA256') and hashlib.sha256(output.read_bytes()).hexdigest()!=proof['filmSHA256']:return False
            if not output.with_suffix('.srt').is_file():return False
            for manifest in ep.glob('*/voice-manifest.json'):
                voice=read(manifest)
                if voice.get('signature')!=proof.get('voiceSignature') or not voice.get('signature'):continue
                if proof.get('voiceProfileID') and voice.get('profileID')!=proof['voiceProfileID']:continue
                takes=voice.get('takes') or []
                if takes and all((manifest.parent/f'line_{i}.wav').is_file() and hashlib.sha256((manifest.parent/f'line_{i}.wav').read_bytes()).hexdigest()==take.get('audioSHA256') for i,take in enumerate(takes,1)):
                    return True
            return False
        except (OSError,ValueError,KeyError,TypeError): return False
    return False

if __name__=='__main__':
    import sys
    import brand_editor
    ep=Path(sys.argv[1])
    proof=read(ep/'verified.json')
    source=read(ep/'delivery.json')['source']
    ok=accepted(source,proof) and brand_editor.current(ep,proof) and (wants_studio(source) or proof.get('voiceModel')=='Chatterbox Multilingual')
    print('current' if ok else 'superseded')
