"""AnimateSwap: replace the person in a reference video with another person, keeping the original
background, camera move, blocking and body motion (Wan2.2-Animate 14B INT8, replace mode, native ComfyUI nodes).

Pipeline (ComfyUI on 127.0.0.1:8189, started with D:\\AnimateSwap\\ComfyUI\\run_animateswap.bat):
  1. prep   - one job over the whole clip: DWPose skeleton (pose video), face crops from the pose keypoints
              (face video, 512x512), SAM3 text-prompted person tracking -> grown + blockified mask, and the
              original frames with the mask painted black (background video). Saved as lossless FFV1.
  2. gen    - one job per 77-frame segment. Segment k>0 re-reads the last 5 frames of segment k-1 as
              continue_motion, so motion carries across the seam; those 5 frames are dropped when stitching.
  3. stitch - concatenate segments, trim to the clip length, put back the original audio.

usage:
  python -I swap.py --video REF.mp4 --person PERSON.png --prompt "..." --out OUT.mp4
         [--width 480 --height 848 --fps 16 --steps 6 --seed 42 --target person --keep-work]
Run with D:\\AnimateSwap\\ComfyUI\\python_embeded\\python.exe or any Python 3.10+ (stdlib only) plus ffmpeg on PATH
or passed with --ffmpeg.
"""
import argparse, json, shutil, subprocess, sys, time, uuid, urllib.request
from pathlib import Path

HOST = "http://127.0.0.1:8189"
ROOT = Path(r"D:\AnimateSwap")
COMFY = ROOT / "ComfyUI" / "ComfyUI"
INPUT, OUTPUT = COMFY / "input", COMFY / "output"
SEG, OVERLAP = 77, 5          # frames per generated segment (4n+1) and frames carried over between segments
NEG = ("色调艳丽，过曝，静态，细节模糊不清，字幕，风格，作品，画作，画面，静止，整体发灰，最差质量，低质量，JPEG压缩残留，"
       "丑陋的，残缺的，多余的手指，画得不好的手部，画得不好的脸部，畸形的，毁容的，形态畸形的肢体，手指融合，杂乱的背景，三条腿")


def log(m):
    print(time.strftime("%H:%M:%S"), m, flush=True)


def api(path, data=None):
    req = urllib.request.Request(HOST + path, data=None if data is None else json.dumps(data).encode(),
                                 headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=60).read() or b"{}")


def run(graph, timeout):
    """Queue a graph, wait for it, return the list of output files (absolute paths)."""
    pid = api("/prompt", {"prompt": graph, "client_id": "animateswap"})["prompt_id"]
    t0 = time.time()
    while time.time() - t0 < timeout:
        time.sleep(5)
        h = api(f"/history/{pid}").get(pid)
        if not h:
            continue
        st = h.get("status", {})
        if st.get("status_str") == "error":
            msgs = [m for m in st.get("messages", []) if m[0] == "execution_error"]
            raise RuntimeError(json.dumps(msgs[-1][1] if msgs else st, ensure_ascii=False)[:1500])
        if st.get("completed"):
            files = []
            for node in h.get("outputs", {}).values():
                for f in node.get("gifs", []) + node.get("videos", []):
                    files.append(OUTPUT / f.get("subfolder", "") / f["filename"])
            return files, time.time() - t0
    raise TimeoutError(f"job {pid} did not finish in {timeout}s")


def save(images, prefix, fps):
    return {"class_type": "VHS_VideoCombine", "inputs": {"images": images, "frame_rate": fps, "loop_count": 0,
            "filename_prefix": prefix, "format": "video/ffv1-mkv", "pingpong": False, "save_output": True}}


def load(name, w, h, skip=0, cap=0, fps=0):
    return {"class_type": "VHS_LoadVideo", "inputs": {"video": name, "force_rate": fps, "custom_width": w,
            "custom_height": h, "frame_load_cap": cap, "skip_first_frames": skip, "select_every_nth": 1, "format": "Wan"}}


def prep_graph(video, job, w, h, fps, target, bg_color="0, 0, 0", block=32, grow=10):
    return {
        "1": load(video, w, h, fps=fps),
        # pose video: body + hands skeleton (face comes from the face crops), as in the Wan-Animate preprocessing
        "2": {"class_type": "DWPreprocessor", "inputs": {"image": ["1", 0], "detect_hand": "enable", "detect_body": "enable",
              "detect_face": "disable", "resolution": 960, "bbox_detector": "yolox_l.onnx",
              "pose_estimator": "dw-ll_ucoco_384_bs5.torchscript.pt", "scale_stick_for_xinsr_cn": "disable"}},
        # face video: crop the face region found from the pose keypoints, resized to 512x512
        "3": {"class_type": "FaceMaskFromPoseKeypoints", "inputs": {"pose_kps": ["2", 1], "person_index": 0}},
        "4": {"class_type": "ImageCropByMaskAndResize", "inputs": {"image": ["1", 0], "mask": ["3", 0], "base_resolution": 512,
              "padding": 0, "min_crop_resolution": 128, "max_crop_resolution": 512}},
        # character mask: SAM3 tracks the person named by `target`, then grow + blockify (as the official replace preprocessing)
        "5": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "sam3.1_multiplex_fp16.safetensors"}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["5", 1], "text": target}},
        "7": {"class_type": "SAM3_VideoTrack", "inputs": {"images": ["1", 0], "model": ["5", 0], "conditioning": ["6", 0],
              "detection_threshold": 0.5, "max_objects": 1, "detect_interval": 1}},
        "8": {"class_type": "SAM3_TrackToMask", "inputs": {"track_data": ["7", 0], "object_indices": ""}},
        "9": {"class_type": "GrowMask", "inputs": {"mask": ["8", 0], "expand": grow, "tapered_corners": True}},
        "10": {"class_type": "BlockifyMask", "inputs": {"masks": ["9", 0], "block_size": block}},
        # background video: original frames with the person region painted black
        "11": {"class_type": "DrawMaskOnImage", "inputs": {"image": ["1", 0], "mask": ["10", 0], "color": bg_color}},
        "12": {"class_type": "MaskToImage", "inputs": {"mask": ["10", 0]}},
        "20": save(["2", 0], f"{job}/pose", fps),
        "21": save(["4", 0], f"{job}/face", fps),
        "22": save(["1", 0] if bg_color == "orig" else ["11", 0], f"{job}/bg", fps),
        "23": save(["12", 0], f"{job}/mask", fps),
    }


def gen_graph(job, person, prompt, w, h, fps, k, skip, prev, steps, seed, face_mode="full"):
    g = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": "wan2.2_animate_14B_int8_convrot.safetensors", "weight_dtype": "default"}},
        "2": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["1", 0], "strength_model": 1.0,
              "lora_name": "lightx2v_I2V_14B_480p_cfg_step_distill_rank64_bf16.safetensors"}},
        # relight LoRA: matches the new person's lighting to the kept background (replace mode)
        "3": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["2", 0], "strength_model": 1.0,
              "lora_name": "WanAnimate_relight_lora_fp16_resized_from_128_to_dynamic_22.safetensors"}},
        "4": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["3", 0], "shift": 8.0}},
        "5": {"class_type": "CLIPLoader", "inputs": {"clip_name": "umt5_xxl_fp8_e4m3fn_scaled.safetensors", "type": "wan", "device": "default"}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["5", 0], "text": prompt}},
        "7": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["5", 0], "text": NEG}},
        "8": {"class_type": "VAELoader", "inputs": {"vae_name": "wan_2.1_vae.safetensors"}},
        "9": {"class_type": "CLIPVisionLoader", "inputs": {"clip_name": "clip_vision_h.safetensors"}},
        "10": {"class_type": "LoadImage", "inputs": {"image": person}},
        "11": {"class_type": "CLIPVisionEncode", "inputs": {"clip_vision": ["9", 0], "image": ["10", 0], "crop": "none"}},
        "12": load(f"{job}/pose.mkv", w, h, skip, SEG),
        "13": load(f"{job}/face.mkv", 512, 512, skip, SEG),
        "14": load(f"{job}/bg.mkv", w, h, skip, SEG),
        "15": load(f"{job}/mask.mkv", w, h, skip, SEG),
        "16": {"class_type": "ImageToMask", "inputs": {"image": ["15", 0], "channel": "red"}},
        "17": {"class_type": "WanAnimateToVideo", "inputs": {
            "positive": ["6", 0], "negative": ["7", 0], "vae": ["8", 0], "width": w, "height": h, "length": SEG,
            "batch_size": 1, "continue_motion_max_frames": OVERLAP, "video_frame_offset": 0,
            "clip_vision_output": ["11", 0], "reference_image": ["10", 0], "face_video": ["13", 0],
            "pose_video": ["12", 0], "background_video": ["14", 0], "character_mask": ["16", 0]}},
        "18": {"class_type": "KSampler", "inputs": {"model": ["4", 0], "positive": ["17", 0], "negative": ["17", 1],
              "latent_image": ["17", 2], "seed": seed + k, "steps": steps, "cfg": 1.0, "sampler_name": "euler",
              "scheduler": "simple", "denoise": 1.0}},
        "19": {"class_type": "TrimVideoLatent", "inputs": {"samples": ["18", 0], "trim_amount": ["17", 3]}},
        "20": {"class_type": "VAEDecode", "inputs": {"samples": ["19", 0], "vae": ["8", 0]}},
        "21": save(["20", 0], f"{job}/seg{k:03d}", fps),
    }
    if face_mode == "none":  # drive the face from pose + reference only (no identity leak from the original speaker)
        del g["17"]["inputs"]["face_video"]
    elif face_mode == "blur":  # keep coarse mouth/eye motion, drop the original speaker's fine facial features
        g["23"] = {"class_type": "ImageScale", "inputs": {"image": ["13", 0], "upscale_method": "area", "width": 96, "height": 96, "crop": "disabled"}}
        g["24"] = {"class_type": "ImageScale", "inputs": {"image": ["23", 0], "upscale_method": "bilinear", "width": 512, "height": 512, "crop": "disabled"}}
        g["17"]["inputs"]["face_video"] = ["24", 0]
    if prev:  # last OVERLAP frames of the previous segment
        g["22"] = load(prev, w, h, max(0, SEG - OVERLAP), OVERLAP)
        g["17"]["inputs"]["continue_motion"] = ["22", 0]
    return g


def count_frames(ffprobe, path):
    out = subprocess.run([ffprobe, "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
                          "stream=nb_read_frames", "-of", "csv=p=0", str(path)], capture_output=True, text=True).stdout
    return int(out.strip() or 0)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--video", required=True); p.add_argument("--person", required=True)
    p.add_argument("--prompt", default="一位男士，穿着与参考图一致，自然地说话和做手势，真实摄影，光线自然")
    p.add_argument("--out", required=True)
    p.add_argument("--width", type=int, default=480); p.add_argument("--height", type=int, default=848)
    p.add_argument("--fps", type=float, default=16); p.add_argument("--steps", type=int, default=6)
    p.add_argument("--seed", type=int, default=42); p.add_argument("--target", default="person")
    p.add_argument("--max-seconds", type=float, default=0, help="only process N seconds (for tests)")
    p.add_argument("--start-seconds", type=float, default=0, help="start N seconds into the video (for tests)")
    p.add_argument("--ffmpeg", default=r"F:\codex\WHFactory\project\work\mixcut-windows-main\publish\bin\ffmpeg.exe")
    p.add_argument("--face-mode", choices=["full", "blur", "none"], default="none",
                   help="full: original face crops drive expressions; blur: coarse motion only; none: pose + reference only")
    p.add_argument("--bg-color", default="0, 0, 0", help="fill for the masked area of the background video (RGB 0-255), or orig = unpainted original frames")
    p.add_argument("--block", type=int, default=32, help="mask block size")
    p.add_argument("--grow", type=int, default=10, help="mask grow in pixels")
    p.add_argument("--keep-work", action="store_true")
    a = p.parse_args()
    ff = a.ffmpeg; fp = str(Path(ff).with_name("ffprobe.exe"))
    job = "job_" + time.strftime("%m%d_%H%M%S_") + uuid.uuid4().hex[:4]
    (INPUT / job).mkdir(parents=True); (OUTPUT / job).mkdir(parents=True, exist_ok=True)
    src = INPUT / job / "ref.mp4"
    cut = ["-t", str(a.max_seconds)] if a.max_seconds else []
    seek = ["-ss", str(a.start_seconds)] if a.start_seconds else []
    subprocess.run([ff, "-v", "error", "-y", *seek, "-i", a.video, *cut, "-an", "-c:v", "libx264", "-crf", "12", str(src)], check=True)
    person = f"{job}/person{Path(a.person).suffix.lower()}"
    shutil.copy2(a.person, INPUT / person)
    log(f"{job}: prep {Path(a.video).name} at {a.width}x{a.height} {a.fps} fps")
    files, sec = run(prep_graph(f"{job}/ref.mp4", job, a.width, a.height, a.fps, a.target, a.bg_color, a.block, a.grow), 3600)
    for f in files:  # move prep outputs to fixed names in the input folder for the segment jobs
        stem = f.name.split("_")[0]
        if stem in ("pose", "face", "bg", "mask") and f.suffix == ".mkv":
            shutil.copy2(f, INPUT / job / f"{stem}.mkv")
    n = count_frames(fp, INPUT / job / "pose.mkv")
    log(f"prep done in {sec:.0f}s, {n} frames")
    segs, k, start, prev = [], 0, 0, None
    while start < n:
        skip = 0 if k == 0 else start - OVERLAP
        files, sec = run(gen_graph(job, person, a.prompt, a.width, a.height, a.fps, k, skip, prev, a.steps, a.seed, a.face_mode), 3600)
        out = next(f for f in files if f.suffix == ".mkv")
        keep = INPUT / job / f"seg{k:03d}.mkv"; shutil.copy2(out, keep)
        segs.append(keep); prev = f"{job}/seg{k:03d}.mkv"
        new = SEG if k == 0 else SEG - OVERLAP
        log(f"segment {k} (frames {start}-{min(n, start + new) - 1}) done in {sec:.0f}s")
        start += new; k += 1
    # stitch: drop the carried-over frames at the head of every segment after the first, trim to n, add audio
    parts = []
    for i, s in enumerate(segs):
        parts.append(f"[{i}:v]trim=start_frame={0 if i == 0 else OVERLAP},setpts=PTS-STARTPTS[v{i}]")
    fc = ";".join(parts) + ";" + "".join(f"[v{i}]" for i in range(len(segs))) + \
        f"concat=n={len(segs)}:v=1:a=0,trim=end_frame={n},setpts=PTS-STARTPTS,fps={a.fps}[v]"
    stitched, filled = INPUT / job / "stitched.mkv", INPUT / job / "filled.mp4"
    cmd = [ff, "-v", "error", "-y"]
    for s in segs:
        cmd += ["-i", str(s)]
    cmd += ["-filter_complex", fc, "-map", "[v]", "-c:v", "ffv1", str(stitched)]
    subprocess.run(cmd, check=True)
    # patch mask fill the model left black, from the original frame (fill_black.py needs numpy + cv2: ComfyUI's Python)
    r = subprocess.run([str(ROOT / "ComfyUI" / "python_embeded" / "python.exe"), "-I", str(Path(__file__).with_name("fill_black.py")),
                        str(stitched), a.video, str(a.start_seconds), str(filled)], capture_output=True, text=True)
    log((r.stdout.strip().splitlines() or ["fill_black: no output"])[-1])
    video = filled if r.returncode == 0 and filled.exists() else stitched
    subprocess.run([ff, "-v", "error", "-y", "-i", str(video), *seek, "-i", a.video, "-map", "0:v", "-map", "1:a?", *cut,
                    "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-shortest", a.out],
                   check=True)
    log(f"done: {a.out}")
    if not a.keep_work:
        shutil.rmtree(INPUT / job, ignore_errors=True); shutil.rmtree(OUTPUT / job, ignore_errors=True)


if __name__ == "__main__":
    main()
