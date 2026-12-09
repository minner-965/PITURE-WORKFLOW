"""Prepare pitch-preserving dialogue before word-level alignment and music mixing."""
from hashlib import sha256
import json
import subprocess

from voice_profile import playback_directory, read, settings


def prepare(ep, recordings):
    destination = playback_directory(ep)
    if destination == recordings[0].parent:
        return recordings
    destination.mkdir(parents=True, exist_ok=True)
    tempo = float(settings()["narrationTempo"])
    manifest = destination / "tempo-manifest.json"
    prior = read(manifest).get("takes", {}) if manifest.exists() else {}
    edit_file = recordings[0].parent / "中句停顿.json"
    pause_edits = read(edit_file) if edit_file.exists() else {}
    ffmpeg = ep.parents[2] / "hyperframes-tools/ffmpeg/bin/ffmpeg.exe"
    takes = {}
    paths = []
    for original in recordings:
        path = destination / original.name
        source_hash = sha256(original.read_bytes()).hexdigest()
        old = prior.get(path.name, {})
        edit = pause_edits.get(original.name, {})
        pause = edit.get("cut") if edit.get("sourceSHA256") == source_hash else None
        if (not path.exists() or old.get("sourceSHA256") != source_hash
                or old.get("pauseCut") != pause
                or old.get("audioSHA256") != sha256(path.read_bytes()).hexdigest()):
            pending = path.with_suffix(".pending.wav")
            # Flush the time stretcher after the final consonant. The mixer trims
            # the resulting trailing silence before adding the inter-scene pause.
            tempo_filter = f"apad=pad_dur=0.10,atempo={tempo:g}"
            filters = ["-af", tempo_filter]
            if pause:
                start, end = map(float, pause)
                if not 0 < start < end:
                    raise ValueError("Invalid pause edit in " + original.name)
                graph = (f"[0:a]asplit=2[a][b];[a]atrim=end={start},asetpts=PTS-STARTPTS[x];"
                         f"[b]atrim=start={end},asetpts=PTS-STARTPTS[y];"
                         f"[x][y]concat=n=2:v=0:a=1,{tempo_filter}[voice]")
                filters = ["-filter_complex", graph, "-map", "[voice]"]
            subprocess.run([
                str(ffmpeg), "-v", "error", "-y", "-i", str(original), *filters, "-ac", "1", "-ar", "24000",
                "-c:a", "pcm_s16le", str(pending)
            ], check=True)
            pending.replace(path)
            path.with_suffix(".asr.json").unlink(missing_ok=True)
        takes[path.name] = dict(sourceSHA256=source_hash, audioSHA256=sha256(path.read_bytes()).hexdigest())
        if pause:
            takes[path.name]["pauseCut"] = pause
        contextual = original.with_suffix(".context-asr.json")
        if contextual.exists():
            aligned = read(contextual)
            if aligned["audioSHA256"] == takes[path.name]["audioSHA256"]:
                asr = path.with_suffix(".asr.json")
                if not asr.exists() or read(asr).get("contextSHA256") != aligned["contextSHA256"]:
                    pending = asr.with_suffix(".align.tmp")
                    pending.write_text(json.dumps(aligned, ensure_ascii=False, indent=2), encoding="utf-8")
                    pending.replace(asr)
        paths.append(path)
    pending = manifest.with_suffix(".tmp")
    pending.write_text(json.dumps(dict(tempo=tempo, takes=takes), indent=2), encoding="utf-8")
    pending.replace(manifest)
    return paths
