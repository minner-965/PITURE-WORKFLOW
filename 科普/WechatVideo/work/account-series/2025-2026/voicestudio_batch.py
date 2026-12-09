"""Single-episode narration using the shared factory CosyVoice recorder."""
import argparse, hashlib, json, os, shutil, sys, unicodedata, re
from pathlib import Path
from contextlib import ExitStack, contextmanager
import time
from voice_profile import signature, voice_directory, selected_voice
scope=Path(__file__).resolve().parent
sys.path.insert(0,str(scope.parents[3]/'矩阵制片/content'))
from render import Speech

@contextmanager
def lock_file(path):
    import msvcrt
    with path.open('a+b') as f:
        if not f.tell(): f.write(b'0'); f.flush()
        while True:
            f.seek(0)
            try: msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1); break
            except OSError: time.sleep(2)
        try: yield
        finally: f.seek(0); msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)

def digest(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def record(ep, limit=None):
    ep=Path(ep).resolve(); dry=voice_directory(ep); dry.mkdir(parents=True,exist_ok=True)
    lines=(ep/'source-lines.txt').read_text('utf-8-sig').splitlines()
    repairs=json.loads((ep/'voice-retakes.json').read_text('utf8')) if (ep/'voice-retakes.json').exists() else {}
    prompt_file=ep/'voice-pronunciation.json'
    prompts=json.loads(prompt_file.read_text('utf-8-sig')) if prompt_file.is_file() else {}
    def words(text): return ''.join(c for c in text if not c.isspace() and not unicodedata.category(c).startswith('P'))
    sig=signature(ep=ep); name=selected_voice(ep); takes=[]
    with ExitStack() as stack:
        speaker=Speech(stack)
        for i,line in enumerate(lines[:limit],1):
            retake=repairs.get(str(i),0); seed=42+37*retake
            prompt=prompts.get(str(i),line)
            if not isinstance(prompt,str) or words(prompt)!=words(line) or re.findall(r'[0-9]+(?:[.．][0-9]+)?[%％]?',prompt)!=re.findall(r'[0-9]+(?:[.．][0-9]+)?[%％]?',line): raise ValueError(f'第 {i} 段读音提示只能调整标点和空白')
            out=dry/f'line_{i}.wav'; meta=dry/f'line_{i}.take.json'
            key=hashlib.sha256(f'{sig}:{retake}:{seed}:{line}:{prompt}'.encode()).hexdigest()
            previous=json.loads(meta.read_text('utf8')) if meta.is_file() else {}
            if not (out.is_file() and previous.get('fingerprint')==key and previous.get('audioSHA256')==digest(out)):
                generated=speaker.record(name,prompt,seed=seed)
                pending=out.with_suffix('.pending.wav'); shutil.copyfile(generated,pending); os.replace(pending,out)
                out.with_suffix('.asr.json').unlink(missing_ok=True)
                previous=dict(text=line,ttsPrompt=prompt,retake=retake,seed=seed,fingerprint=key,audioSHA256=digest(out),medianPitchHz=None)
                meta.write_text(json.dumps(previous,ensure_ascii=False,indent=2),'utf8')
            takes.append(previous)
        if sig!=signature(ep=ep): raise ValueError('录制期间音色配置变化，需重新录制')
        if len(takes)==len(lines):
            identity=speaker.voice_identity(name)
            manifest=dict(provider='cosyvoice-cli',model='CosyVoice 3 Q8',signature=sig,voice=name,identity=identity,serviceVerified=True,takes=takes)
            tmp=dry/'voice-manifest.pending.json';tmp.write_text(json.dumps(manifest,ensure_ascii=False,indent=2),'utf8');os.replace(tmp,dry/'voice-manifest.json')
if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('episode',type=Path);parser.add_argument('--limit',type=int)
    args=parser.parse_args()
    with lock_file(args.episode/'voice.lock'),lock_file(scope/'voice-slot.lock'):
        record(args.episode,args.limit)
