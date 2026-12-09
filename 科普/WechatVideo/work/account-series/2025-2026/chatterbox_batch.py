"""Generate complete Mandarin sentences with the installed, reference-conditioned Chatterbox."""
import argparse
import gc
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time
from contextlib import contextmanager
from unicodedata import normalize,category

series = Path(__file__).resolve().parent
installation = series.parents[3] / '开场配音修订' / 'work'
bundled = series.parents[2] / '_kit/legacy/Chatterbox/work'
if bundled.is_dir():
    installation = bundled
sys.path.insert(0, str(installation / 'pylib'))
sys.path.insert(0, str(installation))
sys.path.insert(2, str(series.parents[1] / 'revision-tools' / 'pylib'))
import numpy as np
from scipy.io import wavfile
from scipy.signal import correlate, find_peaks
import voice
import onnxruntime as ort

RATE = 24000
reference = series.parent / 'chronicle' / '001' / 'dry' / 'line_3.wav'
normal = str.maketrans({'，':',','、':',','？':'?','！':'!','：':',','；':'。','“':'','”':'','‘':'','’':'','「':'','」':'','《':'','》':'','（':',','）':',','—':'-','…':'.'})

def text_ids(sentence):
    text=normalize('NFKC',re.sub(r'([A-Za-z]+)',r' \1 ',sentence.translate(normal))).strip()
    ids=voice.encode_text(text)
    if np.any((ids>=2352)&(ids<voice.START)):
        text=''.join(' ' if category(c)[0] in 'PS' and c not in '.,?!' else c for c in text)
        ids=voice.encode_text(text)
    if np.any((ids>=2352)&(ids<voice.START)):
        raise ValueError('Unsupported symbol in the local text embedding: '+sentence)
    return text,ids

def store_json(path, data):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), 'utf8')
    os.replace(temporary, path)

def pitch(x):
    out = []
    for frame in np.lib.stride_tricks.sliding_window_view(x, 912)[::288]:
        if np.sqrt(np.mean(frame**2)) < .012:
            continue
        y = frame - frame.mean()
        ac = correlate(y, y, method='fft')[len(y)-1:]
        lo, hi = 50, 245
        peaks = find_peaks(ac[lo:hi])[0] + lo
        if len(peaks):
            k = peaks[np.argmax(ac[peaks])]
            if ac[k] > .37 * ac[0]:
                out.append(RATE/k)
    return round(float(np.median(out)),1) if out else None

def parts(text,limit=26):
    if len(text)<=limit:
        return [text]
    spoken=[]
    for sentence in re.findall(r'[^。！？；!?;]+[。！？；!?;]?', text):
        if len(sentence)<=limit:
            spoken.append(sentence)
            continue
        for clause in re.findall(r'[^，、,]+[，、,]?',sentence):
            spoken.append(clause.rstrip('，、,')+'。' if clause.endswith(('，','、',',')) else clause)
    return [s.strip() for s in spoken if s.strip()]

class Speech:
    def __init__(self):
        def load(name):
            options=ort.SessionOptions()
            options.intra_op_num_threads=2
            options.inter_op_num_threads=1
            options.graph_optimization_level=ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            options.enable_cpu_mem_arena=False
            options.enable_mem_pattern=False
            options.add_session_config_entry('session.intra_op.allow_spinning','0')
            options.add_session_config_entry('session.inter_op.allow_spinning','0')
            print('Opening local voice graph '+name,flush=True)
            return ort.InferenceSession(str(installation/'chatterbox/onnx'/(name+'.onnx')),
                    sess_options=options,providers=['CPUExecutionProvider'])
        self.embed = load('embed_tokens')
        self.lm = load('language_model_q4')
        self.decoder = load('conditional_decoder')
        self.condition, self.prompt, self.speaker, self.features = [
            np.load(installation / (name + '.npy')) for name in ('conditions','prompt','speaker','features')]
        self.keys = [arg.name for arg in self.lm.get_inputs() if arg.name.startswith('past_key_values.')]

    def say(self, sentence, expressive, retry=False):
        text,ids = text_ids(sentence)
        pos = np.where(ids >= voice.START, 0, np.arange(ids.shape[1],dtype=np.int64)[None,:]-1)
        cache = {k:np.zeros((1,16,0,64),np.float32) for k in self.keys}
        tokens = [voice.START]
        start=time.monotonic()
        rng=np.random.default_rng(int.from_bytes(hashlib.sha256(text.encode()).digest()[:4],'little'))
        for step in range(min(620, max(110, len(text)*10+45))):
            vec = self.embed.run(None, {'input_ids':ids,'position_ids':pos,
                    'exaggeration':np.array([expressive],np.float32)})[0]
            if step == 0:
                vec = np.concatenate([self.condition,vec],axis=1)
                prefix = vec.shape[1]
            result = self.lm.run(None,{'inputs_embeds':vec,'attention_mask':np.ones((1,prefix+step),np.int64),**cache})
            scores = result[0][0,-1,:].copy()
            previous = np.unique(tokens)
            scores[previous] = np.where(scores[previous]<0,scores[previous]*1.2,scores[previous]/1.2)
            if retry:
                best=np.argpartition(scores,-22)[-22:]
                weight=np.exp((scores[best]-np.max(scores[best]))/.64)
                token=int(rng.choice(best,p=weight/weight.sum()))
            else:
                token = int(np.argmax(scores))
            if token == voice.STOP:
                break
            tokens.append(token)
            ids = np.array([[token]],np.int64)
            pos = np.array([[step+1]],np.int64)
            cache = dict(zip(self.keys,result[1:]))
        else:
            raise ValueError('Incomplete sentence: '+sentence)
        generated = np.array([tokens[1:]],np.int64)
        print(f'{generated.size} speech tokens in {time.monotonic()-start:.1f}s',flush=True)
        audio = self.decoder.run(None,{'speech_tokens':np.concatenate([self.prompt,generated],axis=1),
                    'speaker_embeddings':self.speaker,'speaker_features':self.features})[0].squeeze()
        if audio.ndim != 1 or len(audio)<RATE*.25 or not np.isfinite(audio).all():
            raise ValueError('Invalid voice samples')
        active = np.flatnonzero(np.abs(audio)>max(.003, np.max(np.abs(audio))*.022))
        if not len(active):
            raise ValueError('Silent sentence')
        return np.ascontiguousarray(audio[max(0,active[0]-1320):min(len(audio),active[-1]+2161)])

def generate(ep, engine=None):
    ep = ep.resolve()
    lines = (ep/'source-lines.txt').read_text('utf-8-sig').splitlines()
    dry = ep/'dry'
    dry.mkdir(exist_ok=True)
    r = hashlib.sha256(reference.read_bytes()).hexdigest()
    model_rev = (installation/'chatterbox/revision.txt').read_text().strip()
    repair_path=ep/'voice-retakes.json'
    repairs=json.loads(repair_path.read_text('utf8')) if repair_path.exists() else {}
    cache = dry/'sentences'
    cache.mkdir(exist_ok=True)
    takes = []
    for i,line in enumerate(lines,1):
        wav = dry/f'line_{i}.wav'
        meta = dry/f'line_{i}.take.json'
        take_number=repairs.get(str(i),0)
        variant=(' take '+str(take_number)) if take_number else ''
        fingerprint = hashlib.sha256((model_rev+r+'conversational-v1'+line+variant).encode()).hexdigest()
        if wav.exists() and meta.exists():
            previous = json.loads(meta.read_text('utf8'))
            if previous.get('fingerprint') == fingerprint and hashlib.sha256(wav.read_bytes()).hexdigest()==previous['audioSHA256']:
                takes.append(previous)
                continue
        rendered = []
        segments=[]
        for full in re.findall(r'[^。！？；!?;]+[。！？；!?;]?',line):
            prior_key=hashlib.sha256((model_rev+r+full+'0.32').encode()).hexdigest()
            new_key=hashlib.sha256((model_rev+r+full+'zh-0.32'+variant).encode()).hexdigest()
            if (cache/(new_key+'.npy')).is_file() or (not take_number and (cache/(prior_key+'.npy')).is_file()):
                segments.append(full)
            else:
                segments.extend(parts(full,15 if take_number else 26))
        for sentence in segments:
            print(f'{ep.name} {i}/{len(lines)} {sentence}',flush=True)
            part_key=hashlib.sha256((model_rev+r+sentence+'zh-0.32'+variant).encode()).hexdigest()
            cached=cache/(part_key+'.npy')
            previous=cache/(hashlib.sha256((model_rev+r+sentence+'0.32').encode()).hexdigest()+'.npy')
            if cached.is_file():
                chunk=np.load(cached,allow_pickle=False)
            elif previous.is_file() and not take_number:
                chunk=np.load(previous,allow_pickle=False)
            else:
                if engine is None:
                    engine=Speech()
                try:
                    chunk=engine.say(sentence,.32 if not take_number else (.28+.035*(take_number%5)),retry=bool(take_number))
                except ValueError as err:
                    print(f'Recording another complete take: {err}',flush=True)
                    chunk=engine.say(sentence,.37,retry=True)
                tmp_part=cached.with_suffix('.tmp.npy')
                np.save(tmp_part,chunk)
                os.replace(tmp_part,cached)
            if rendered:
                rendered.append(np.zeros(round(RATE*.12),np.float32))
            rendered.append(chunk)
            gc.collect()
        x = np.concatenate(rendered)
        if i == 1:
            f0 = pitch(x)
            if f0 and abs(12*np.log2(f0/212))>3.0:
                if engine is None:
                    engine=Speech()
                candidate = engine.say(line,.18)
                candidate_f0 = pitch(candidate)
                if candidate_f0 and abs(np.log(candidate_f0/212))<abs(np.log(f0/212)):
                    x = candidate
        tmp = wav.with_suffix('.tmp.wav')
        wavfile.write(tmp,RATE,np.round(np.clip(x,-.998,.998)*32767).astype('int16'))
        os.replace(tmp,wav)
        wav.with_suffix('.asr.json').unlink(missing_ok=True)
        take = dict(fingerprint=fingerprint,retake=take_number,text=line,seconds=round(len(x)/RATE,3),
                    medianPitchHz=pitch(x),audioSHA256=hashlib.sha256(wav.read_bytes()).hexdigest())
        store_json(meta,take)
        takes.append(take)
    manifest = dict(model='Chatterbox Multilingual',revision=model_rev,reference=str(reference),
                    referenceSHA256=r,takes=takes)
    store_json(dry/'voice-manifest.json',manifest)
    print(f'{ep.name} voice complete',flush=True)

@contextmanager
def recording_lock(path):
    import msvcrt
    with path.open('a+b') as guard:
        if guard.tell()==0:
            guard.write(b'0');guard.flush()
        while True:
            guard.seek(0)
            try:
                msvcrt.locking(guard.fileno(),msvcrt.LK_NBLCK,1)
                break
            except OSError:
                time.sleep(5)
        try:
            yield
        finally:
            guard.seek(0)
            msvcrt.locking(guard.fileno(),msvcrt.LK_UNLCK,1)

if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('folder',type=Path)
    folder=parser.parse_args().folder.resolve()
    with recording_lock(folder/'voice.lock'),recording_lock(series/'voice-slot.lock'):
        generate(folder)
