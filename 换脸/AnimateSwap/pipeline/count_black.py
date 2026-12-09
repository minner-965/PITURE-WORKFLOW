"""Count leftover pure-black 16x16 blocks (the mask fill the model failed to replace) per video.
A block counts when it is almost uniformly black (max < 14) and the same spot in the original reference is not.
usage: python count_black.py ORIGINAL.mp4 START_SECONDS RESULT.mp4 [RESULT2.mp4 ...]"""
import subprocess, sys
import numpy as np, cv2

FF = r"F:\codex\WHFactory\project\work\mixcut-windows-main\publish\bin\ffmpeg.exe"


def frames(path, ss=0.0, t=None, w=480, h=848):
    cmd = [FF, "-v", "error", "-ss", str(ss), "-i", path] + (["-t", str(t)] if t else []) + \
          ["-vf", f"fps=16,scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "gray", "-"]
    raw = subprocess.run(cmd, capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w)


orig, ss, results = sys.argv[1], float(sys.argv[2]), sys.argv[3:]
for r in results:
    out = frames(r)
    ref = frames(orig, ss, len(out) / 16 + 0.1)[:len(out)]
    n = min(len(out), len(ref))
    B = 16
    o = out[:n, : (848 // B) * B, : (480 // B) * B].reshape(n, 848 // B, B, 480 // B, B).max(axis=(2, 4))
    q = ref[:n, : (848 // B) * B, : (480 // B) * B].reshape(n, 848 // B, B, 480 // B, B).max(axis=(2, 4))
    bad = (o < 7) & (q >= 30)
    per = bad.sum(axis=(1, 2))
    print(f"{r}: {int(per.sum())} black blocks over {n} frames, {int((per > 0).sum())} frames affected, worst frame {int(per.max())}")
