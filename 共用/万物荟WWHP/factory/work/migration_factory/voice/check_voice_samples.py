"""Compare two isolated VoiceStudio short test readings with their packed references."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import wave

from faster_whisper import WhisperModel
import numpy as np
import sherpa_onnx


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("bundle",type=Path)
    parser.add_argument("--report",type=Path)
    args=parser.parse_args()
    root=args.bundle.resolve()
    assets=root/"voice-assets"
    cache=assets/"local/OmniVoice/hf_cache"
    ff=next((assets/"roaming/OmniVoice/media_tools").glob("ffbin-*/win32/ffmpeg.exe"))
    weights=next((cache/"models--deepdml--faster-whisper-large-v3-turbo-ct2/snapshots").glob("*/model.bin")).parent
    whisper=WhisperModel(str(weights),device="cpu",compute_type="int8",cpu_threads=2,local_files_only=True)
    embedder=sherpa_onnx.SpeakerEmbeddingExtractor(sherpa_onnx.SpeakerEmbeddingExtractorConfig(
        model=str(cache/"3dspeaker_speech_campplus_sv_zh-cn_16k-common.onnx"),num_threads=1))
    state=assets/"roaming/OmniVoice/engines/cosyvoice-gguf/preview-data"
    roles={"zhenzhen":"5f44ffc0","yangping":"9524645c"}
    def signal(file):
        cmd=[ff,"-nostdin","-v","error","-i",file,"-ar","16000","-ac","1","-f","f32le","-"]
        return np.frombuffer(subprocess.check_output(cmd),"<f4").copy()
    def embedding(audio):
        stream=embedder.create_stream()
        stream.accept_waveform(16000,audio)
        stream.input_finished()
        vec=np.array(embedder.compute(stream))
        return vec/np.linalg.norm(vec)
    refs={}
    expected='我们先看样品再确认包装'
    with sqlite3.connect((state/"omnivoice.db").as_uri()+"?mode=ro",uri=True) as db:
        for name,role in roles.items():
            row=db.execute("SELECT ref_audio_path FROM voice_profiles WHERE id=?",(role,)).fetchone()
            refs[name]=embedding(signal(state/"voices"/row[0]))
    readings={}
    for name,role in roles.items():
        path=root/"voice-test"/(name+"-test.wav")
        audio=signal(path)
        segments,_=whisper.transcribe(audio,language="zh",beam_size=3,temperature=0,
                                      condition_on_previous_text=False,vad_filter=False)
        text="".join(s.text for s in segments).strip()
        cleaned=re.sub(r"[^\u3400-\u9fff]","",text).translate(str.maketrans("們樣確認裝","们样确认装"))
        vec=embedding(audio)
        with wave.open(str(path)) as wav:
            sr=wav.getframerate()
            duration=wav.getnframes()/sr
        readings[name]=dict(role=role,transcript=text,expected=expected,exact_words=cleaned==expected,
                            seconds=round(duration,3),sample_rate=sr,peak_dbfs=round(float(20*np.log10(np.max(np.abs(audio)))),2),
                            voice_cosine={key:round(float(v@vec),4) for key,v in refs.items()},
                            sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    report={"reference_sentence":expected,"packaged_windows_cpu":True,"engine":"cosyvoice-gguf",
            "readings":readings}
    output=json.dumps(report,ensure_ascii=False,indent=2)
    print(output)
    if args.report:
        args.report.write_text(output,"utf-8")
    if not all(row["exact_words"] for row in readings.values()):
        raise SystemExit("Review transcribed words against the sample text.")


if __name__=="__main__":
    main()
