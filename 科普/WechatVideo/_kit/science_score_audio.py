"""Compare the rendered music with the intended sound, in contiguous windows, using local CLAP."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import types

import numpy as np
from transformers import ClapFeatureExtractor

KIT = Path(__file__).resolve().parent
WORKSPACE = KIT.parents[1]
FF = KIT.parent/"work/hyperframes-tools/ffmpeg/bin/ffmpeg.exe"
sys.path.insert(0, str(WORKSPACE/"WHFactory/project/work/wanwuhui_1125/promo"))
sys.modules.setdefault("factory_locations", types.SimpleNamespace(BUNDLE=WORKSPACE/"WHFactory"))
import audition


def compare(ep):
    score=json.loads((ep/"配乐创作.json").read_text("utf-8-sig"))
    brief=score["brief"]
    instruments=", ".join(str(brief[k]).replace("_"," ") for k in ("lead","harmony","bass"))
    expected=brief.get("listeningCue") or "Acoustic chamber music, an instrumental documentary underscore with "+instruments
    unwanted=brief.get("wrongTone") or "Overwhelming, ominous cinematic trailer music, pounding drums and big dramatic hits."
    prompts={"written":[expected,"An instrumental acoustic ensemble playing "+instruments+" in a measured, clear rhythm."],
             "wrong":[unwanted,"Spoken words, loud vocals and singing dominate the soundtrack."]}
    audition.PROMPTS=prompts
    refs=audition.text_vectors();net=audition.session(audition.MODELS/"onnx/audio_model_quantized.onnx",3)
    prep=ClapFeatureExtractor.from_pretrained(str(audition.MODELS),local_files_only=True)
    file=ep/"music.wav";sha=hashlib.sha256(file.read_bytes()).hexdigest()
    data=subprocess.run([str(FF),"-v","error","-i",str(file),"-ac","1","-ar","48000","-f","f32le","-"],check=True,capture_output=True).stdout
    track=np.frombuffer(data,"<f4")
    windows=[]
    for i in range(0,len(track),480000):
        clip=track[i:i+480000]
        features=prep(clip,sampling_rate=48000,return_tensors="np")["input_features"].astype("float32")
        vector=audition.unit(net.run(None,{"input_features":features})[0])[0]
        similarity={k:round(float(np.max(v@vector))*100,3) for k,v in refs.items()}
        windows.append(dict(start=round(i/48000,3),end=round((i+len(clip))/48000,3),**similarity))
    duration=len(track)/48000
    bad_fraction=sum(row["end"]-row["start"] for row in windows if row["wrong"]-row["written"]>3)/duration
    return dict(musicSHA256=sha,model=json.loads((audition.MODELS/"config.json").read_text("utf8")).get("_name_or_path"),modelFile=str(audition.MODELS/"onnx/audio_model_quantized.onnx"),
                prompts=prompts,windows=windows,opposingFraction=round(bad_fraction,4))


if __name__=="__main__":
    ep=Path(sys.argv[1]).resolve()
    print(json.dumps(compare(ep),ensure_ascii=False))

