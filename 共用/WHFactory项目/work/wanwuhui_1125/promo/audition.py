"""Compare real library excerpts with commercial and suspense reference descriptions."""
from factory_locations import BUNDLE
import json
import hashlib
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer
from transformers import ClapFeatureExtractor

HERE=Path(__file__).resolve().parent
MODELS=HERE/'models'
ARCHIVE=Path('E:/共享文件夹/素材库/配乐/bgm')
FF=(BUNDLE / 'runtime/MixCut/bin/ffmpeg.exe')
CACHE=HERE/'excerpts'
CACHE.mkdir(exist_ok=True)
PROMPTS={
    'brand': [
        'Bright upbeat instrumental background music for a friendly corporate brand commercial.',
        'Positive uplifting promotional background music, clean major chords and a steady pop beat.',
        'An optimistic advertising music bed, warm and professional, light guitar, keys and drums.',
        'Cheerful, polished production music for a product presentation and company video.',
    ],
    'sunny': [
        'Happy sunny instrumental music with a smiling playful melody.',
        'Warm major key pop music with a bouncy rhythm and a confident bright melody.',
        'Bright acoustic guitar strumming with a light beat, positive and inviting.',
    ],
    'business': [
        'Confident, optimistic instrumental background music with a clean steady groove for business.',
        'Inspiring corporate presentation music with piano, guitar and a steady rhythm.',
        'An upbeat modern pop instrumental, steady and moving forward.',
    ],
    'suspense': [
        'Sinister suspense music, eerie and disturbing. A dark drone from a mystery thriller.',
        'Quiet creepy, unsettling background music from a scary film.',
        'Tense, foreboding espionage music with ominous pulsing low notes.',
        'Dark mysterious cinematic underscore, dissonant, anxious, very suspenseful.',
    ],
    'somber': [
        'Sad melancholic piano music in a minor key.',
        'Lonely atmospheric ambient music with sparse notes, reverberating in the distance.',
        'Ethereal ghostly ambient synthesizer music, gloomy and brooding.',
    ],
    'aggressive':[
        'An aggressive pounding trailer soundtrack with dark, menacing drums and sudden impacts.',
        'Tense chase music with a harsh, dramatic build-up.',
    ],
    'silly':[
        'Sneaky mischievous cartoon comedy music, quirky pizzicato plucks and tiptoeing.',
        'A silly comedy sound cue with strange wobbly notes and goofy sound effects.',
    ],
    'singing':['A singer singing lyrics over music, prominent lead vocals.'],
    'instrumental':['Instrumental music only, a clean backing track with no singing or lyrics.'],
    'keys':['Bright rhythmic keyboard and piano playing chords in pop music.'],
    'guitar':['Acoustic guitar playing cheerful strummed chords in a pop music track.'],
    'pop':['A clean pop drum groove, rhythmic bass guitar and crisp snare drums.'],
}

def session(path, threads=2):
    options=ort.SessionOptions()
    options.intra_op_num_threads=threads
    options.inter_op_num_threads=1
    return ort.InferenceSession(str(path),options,providers=['CPUExecutionProvider'])

def unit(a):return a/(np.linalg.norm(a,axis=-1,keepdims=True)+1.e-12)

def text_vectors():
    model=session(MODELS/'onnx/text_model_quantized.onnx')
    tok=Tokenizer.from_file(str(MODELS/'tokenizer.json'));tok.no_padding()
    out={}
    for k,descriptions in PROMPTS.items():
        lines=[]
        for d in descriptions:
            ids=np.array([tok.encode(d).ids],dtype=np.int64)
            lines.append(unit(model.run(None,{'input_ids':ids})[0])[0])
        out[k]=np.array(lines)
    return out

def archive_audio(path):
    cmd=[str(FF),'-v','error','-nostdin','-i',str(path),'-map','0:a:0','-ac','1',
         '-ar','48000','-f','f32le','-']
    return np.frombuffer(subprocess.check_output(cmd,stderr=subprocess.DEVNULL),'<f4')

def score_vectors(embedding, refs):
    scores={k:round(100*float(np.mean(v@embedding)),3) for k,v in refs.items()}
    pos=.39*scores['brand']+.39*scores['sunny']+.22*scores['business']
    neg=.61*scores['suspense']+.25*scores['somber']+.06*scores['aggressive']+.08*scores['silly']
    scores['contrast']=round(pos-neg,3)
    return scores

def run(mode, selected, custom_times=None):
    meta=json.loads((HERE.parent/'music-library.json').read_text('utf8'))
    refs=text_vectors()
    net=session(MODELS/'onnx/audio_model_quantized.onnx',3)
    proc=ClapFeatureExtractor.from_pretrained(str(MODELS),local_files_only=True)
    reports={}
    for item in meta:
        name=item['key']; dur=item['duration']
        if selected and not any(name.startswith(s) for s in selected):continue
        if dur<45 and mode!='first':continue
        if mode=='first':
            stamps=[3,18,min(35,max(0,int(dur)-11))]
        elif custom_times is not None:
            stamps=custom_times
        else:
            # Several whole, continuous film-length windows can be evaluated on each candidate.
            end=min(126,int(dur)-10)
            stamps=list(range(0,end+1,5))
            if end not in stamps:stamps.append(end)
        source=next(p for p in ARCHIVE.iterdir() if p.is_file() and p.stem==name and p.suffix.lower() in ('.mp3','.m4a'))
        identity=hashlib.sha256(source.read_bytes()).hexdigest()
        report=[]; track=None
        for start in sorted(set(stamps)):
            if start>dur-9.95:continue
            cached=CACHE/f'{identity}-{start}.npy'
            if cached.is_file():
                vector=np.load(cached)
            else:
                if track is None:track=archive_audio(source)
                clip=track[int(start*48000):int((start+10)*48000)]
                feats=proc(clip,sampling_rate=48000,return_tensors='np')['input_features'].astype('float32')
                vector=unit(net.run(None,{'input_features':feats})[0])[0]
                np.save(cached,vector)
            d=score_vectors(vector,refs);d['start']=start;report.append(d)
        if not report:continue
        reports[name]=report
        print(name[:6],round(np.mean([q['contrast'] for q in report]),2),
              [(q['start'],q['contrast']) for q in report[:3]],flush=True)
        (HERE/(mode+'-results.json')).write_text(json.dumps(reports,indent=2),'utf8')

if __name__=='__main__':run(sys.argv[1],sys.argv[2:])
