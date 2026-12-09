r"""Turn the music down in a film made by the WHFactory engine, without touching the picture or the engine.

The engine sets music by overall level (about 6 dB under the voice). A bright track can still cover the words, so here the
music is lowered until it sits --margin dB under the voice in the 1-4 kHz band, where speech is understood. It is only ever
lowered. Uses the engine's own stems (voice/music/effects-master.wav) next to delivery.json.

usage: ComfyUI python lower_music.py --film FILM.mp4 --delivery ...\delivery.json --out OUT.mp4 [--margin 12]
"""
import argparse, subprocess, tempfile, wave
from pathlib import Path
import numpy as np

FF = r"F:\codex\WHFactory\project\work\mixcut-windows-main\publish\bin\ffmpeg.exe"


def read(p):
    with wave.open(str(p)) as w:
        assert w.getsampwidth() == 2, p
        x = np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float64).reshape(-1, w.getnchannels()) / 32768
        return (np.repeat(x, 2, 1) if x.shape[1] == 1 else x), w.getframerate()


def rms_frames(x, sr):
    h = sr // 100
    x = x[:len(x) // h * h].reshape(-1, h)
    return (x ** 2).mean(1)


def band(x, sr, lo, hi):
    f = np.fft.rfft(x); q = np.fft.rfftfreq(len(x), 1 / sr)
    f[(q < lo) | (q >= hi)] = 0
    return np.fft.irfft(f, len(x))


def margin(voice, music, sr, lo, hi):
    v, m = voice.mean(1), music.mean(1)
    p = rms_frames(v, sr); on = p > p.max() * 0.0036          # frames with speech
    return 10 * np.log10(rms_frames(band(v, sr, lo, hi), sr)[on].mean() / rms_frames(band(m, sr, lo, hi), sr)[on].mean())


def main():
    p = argparse.ArgumentParser()
    for k in ("film", "delivery", "out"):
        p.add_argument("--" + k, required=True)
    p.add_argument("--margin", type=float, default=12)
    a = p.parse_args()
    if Path(a.out).resolve() == Path(a.film).resolve():
        raise ValueError("--out must differ from --film")
    d = Path(a.delivery).parent
    (v, sr), (m, _), (e, _) = (read(d / f"{n}-master.wav") for n in ("voice", "music", "effects"))
    n = min(map(len, (v, m, e))); v, m, e = v[:n], m[:n], e[:n]
    now = margin(v, m, sr, 1000, 4000)
    cut = max(0.0, a.margin - now)
    mix = v + m * 10 ** (-cut / 20) + e
    mix *= min(1.0, 10 ** (-2 / 20) / np.abs(mix).max())      # engine ceiling: -2 dBFS
    print(f"1-4 kHz: music was {now:.1f} dB under the voice; lowered by {cut:.1f} dB; "
          f"overall now {margin(v, m, sr, 80, 12000) + cut:.1f} dB under")
    with tempfile.TemporaryDirectory() as t:
        w = Path(t) / "mix.wav"
        with wave.open(str(w), "wb") as f:
            f.setnchannels(2); f.setsampwidth(2); f.setframerate(sr)
            f.writeframes((mix * 32767).round().astype("<i2").tobytes())
        subprocess.run([FF, "-v", "error", "-y", "-i", a.film, "-i", str(w), "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                        "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart", a.out], check=True)


if __name__ == "__main__":
    main()
