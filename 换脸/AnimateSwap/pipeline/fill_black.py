"""Patch leftover mask fill in an AnimateSwap result.
Replace mode paints the person's (grown, blockified) mask black in the background video. Sometimes the model
leaves bits of that black untouched in the ring between the original person's outline and the blocky mask.
That ring is real background in the original frame, so every fully black 8x8 block (max < 7) whose spot in
the original is not dark (max >= 30) is copied back from the original, with a 2-pixel feather.
Textured dark clothing or hair never has a whole 8x8 block under 7, so it is left alone.
usage: python fill_black.py RESULT.mp4 ORIGINAL.mp4 START_SECONDS OUT.mp4   (video only, no audio)"""
import subprocess, sys
import numpy as np, cv2

FF = r"F:\codex\WHFactory\project\work\mixcut-windows-main\publish\bin\ffmpeg.exe"
B = 8


def probe(path):
    out = subprocess.run([str(__import__("pathlib").Path(FF).with_name("ffprobe.exe")), "-v", "error", "-select_streams",
                          "v:0", "-show_entries", "stream=width,height,r_frame_rate", "-of", "csv=p=0", path],
                         capture_output=True, text=True).stdout.strip().split(",")
    num, den = out[2].split("/")
    return int(out[0]), int(out[1]), float(num) / float(den)


def reader(path, w, h, fps, ss=0.0):
    p = subprocess.Popen([FF, "-v", "error", "-ss", str(ss), "-i", path, "-vf", f"fps={fps},scale={w}:{h}",
                          "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE)
    while True:
        buf = p.stdout.read(w * h * 3)
        if len(buf) < w * h * 3:
            break
        yield np.frombuffer(buf, np.uint8).reshape(h, w, 3)


def main():
    res, orig, ss, out = sys.argv[1], sys.argv[2], float(sys.argv[3]), sys.argv[4]
    w, h, fps = probe(res)
    enc = subprocess.Popen([FF, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}", "-r", str(fps),
                            "-i", "-", "-c:v", "libx264", "-crf", "14", "-pix_fmt", "yuv420p", out], stdin=subprocess.PIPE)
    hb, wb = h // B, w // B
    fixed = frames = 0
    for a, o in zip(reader(res, w, h, fps), reader(orig, w, h, fps, ss)):
        ga = a[:hb * B, :wb * B].max(axis=2).reshape(hb, B, wb, B).max(axis=(1, 3))
        go = o[:hb * B, :wb * B].max(axis=2).reshape(hb, B, wb, B).max(axis=(1, 3))
        bad = (ga < 7) & (go >= 30)
        frames += 1
        if bad.any():
            fixed += int(bad.sum())
            m = np.zeros((h, w), np.float32)
            m[:hb * B, :wb * B] = np.kron(bad, np.ones((B, B))).astype(np.float32)
            m = cv2.GaussianBlur(cv2.dilate(m, np.ones((3, 3), np.uint8)), (0, 0), 2)[..., None]
            a = (o.astype(np.float32) * m + a.astype(np.float32) * (1 - m)).astype(np.uint8)
        enc.stdin.write(np.ascontiguousarray(a).tobytes())
    enc.stdin.close(); enc.wait()
    print(f"filled {fixed} black blocks over {frames} frames")


if __name__ == "__main__":
    main()
