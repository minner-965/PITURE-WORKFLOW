"""Prepare the optional MOSS Nano engine from verified offline public artifacts."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import zipfile


def inside(folder,name):
    file=(folder/name).resolve()
    if not file.is_relative_to(folder):
        raise ValueError("Invalid archive member: "+name)
    return file


def file_sha(path):
    with path.open("rb") as data:
        return hashlib.file_digest(data,"sha256").hexdigest()


def main():
    bundle=Path(sys.argv[1]).resolve(strict=True)
    assets=bundle/"voice-assets"
    source=assets/"optional-moss"
    base=assets/"roaming/uv/python/cpython-3.10.21-windows-x86_64-none/python.exe"
    fp=assets/"roaming/OmniVoice/engines/cosyvoice/CosyVoice/.venv/Lib/site-packages"
    if not source.is_dir() or not fp.is_dir() or not base.is_file():
        raise ValueError("Extract the voice runtime, FP companion and optional MOSS first.")
    restore=(assets/"legacy-runtime/MOSS-TTS-Nano").resolve()
    if not restore.is_relative_to(assets.resolve()):
        raise ValueError("This target redirects outside the isolated package.")
    restore.mkdir(parents=True,exist_ok=True)
    manifest=json.loads((source/"provenance.json").read_text("utf-8"))
    manifest+=json.loads((source/"wheels/sources.json").read_text("utf-8"))
    for row in manifest:
        if file_sha(inside(source,row["name"]))!=row["sha256"]:
            raise ValueError("Legacy asset mismatch: "+row["name"])
    repo=next((source/"code").glob("*.tar.gz"))
    with tarfile.open(repo) as arc:
        for item in arc:
            if not item.isfile():
                continue
            # GitHub archives have a single revision-named top-level directory.
            parts=Path(item.name).parts[1:]
            if not parts: continue
            target=inside(restore,str(Path(*parts)))
            target.parent.mkdir(parents=True,exist_ok=True)
            with arc.extractfile(item) as data,target.open("wb") as out:
                shutil.copyfileobj(data,out)
    venv=restore/".venv"
    subprocess.run([base,"-m","venv","--without-pip",venv],check=True)
    site=(venv/"Lib/site-packages").resolve()
    for whl in sorted((source/"wheels").glob("*.whl")):
        with zipfile.ZipFile(whl) as arc:
            for item in arc.infolist():
                if item.is_dir(): continue
                target=inside(site,item.filename)
                target.parent.mkdir(parents=True,exist_ok=True)
                with arc.open(item) as data,target.open("wb") as out:
                    shutil.copyfileobj(data,out)
    (site/"factory-shared.pth").write_text(str(restore)+"\n"+str(fp)+"\n","utf-8")
    env=os.environ.copy()
    env.update(OMNIVOICE_MOSS_TTS_NANO_DIR=str(restore),OMNIVOICE_MOSS_TTS_MODEL=str(source/"tts"),
               OMNIVOICE_MOSS_TTS_TOKENIZER=str(source/"codec"),HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1")
    env.pop("PYTHONHOME",None)
    env.pop("PYTHONPATH",None)
    command="import torch,torchaudio,transformers,sentencepiece,moss_tts_nano_runtime;print(torch.__version__,torchaudio.__version__,transformers.__version__,torchaudio.list_audio_backends());assert transformers.__version__=='4.57.1' and torchaudio.list_audio_backends()"
    subprocess.run([venv/"Scripts/python.exe","-c",command],check=True,env=env)
    (restore/"engine-env.json").write_text(json.dumps({k:env[k] for k in (
        "OMNIVOICE_MOSS_TTS_NANO_DIR","OMNIVOICE_MOSS_TTS_MODEL","OMNIVOICE_MOSS_TTS_TOKENIZER")},
        ensure_ascii=False,indent=2),"utf-8")
    print("Optional engine restored and import-tested. Environment:",restore/"engine-env.json")


if __name__=="__main__":
    main()
