"""One-off: build sidecar/comfyui/workflows/* templates from the tested bench workflows."""
import json, copy
from pathlib import Path

REPO = Path(r"F:\codex\WHFactory\project\work\mixcut-windows-main")
SRC = REPO / "tools" / "gpu-bench" / "workflows"
DST = REPO / "sidecar" / "comfyui" / "workflows"
DST.mkdir(parents=True, exist_ok=True)


def load(name):
    return json.loads((SRC / name).read_text(encoding="utf-8"))


def P(name):
    return "${" + name + "}"


templates = []


def add(tid, src, title, line, params, outputs, edit=None, timeout_s=1200, exclusive=False, notes=""):
    wf = load(src)
    if edit:
        edit(wf)
    for p in params:
        node = wf[p["node"]]
        if p["input"] not in node["inputs"]:
            raise SystemExit(f"{tid}: node {p['node']} has no input {p['input']}")
        if p.get("required"):
            node["inputs"][p["input"]] = P(p["name"])
        else:
            p["default"] = node["inputs"][p["input"]]
    (DST / f"{tid}.json").write_text(json.dumps(wf, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    entry = {"id": tid, "file": f"{tid}.json", "title": title, "line": line, "timeout_s": timeout_s,
             "exclusive": exclusive, "params": params, "outputs": outputs, "tested_from": f"tools/gpu-bench/workflows/{src}"}
    if notes:
        entry["notes"] = notes
    templates.append(entry)


def img(name, node, desc):
    return {"name": name, "node": node, "input": "image", "type": "image", "required": True, "description": desc}


def aud(name, node, desc):
    return {"name": name, "node": node, "input": "audio", "type": "audio", "required": True, "description": desc}


def opt(name, node, inp, typ, desc):
    return {"name": name, "node": node, "input": inp, "type": typ, "required": False, "description": desc}


def prefix(node):
    return opt("output_prefix", node, "filename_prefix", "text", "Output path under ComfyUI/output, without extension")


# C0 image to video
add("c0_image_to_video", "c0_wan21_i2v_q8.json", "Image to video (Wan2.1-I2V Q8_0, 4 steps)", "C0", [
    img("start_image", "9", "First frame / identity image"),
    opt("prompt", "5", "text", "text", "Positive prompt"),
    opt("negative_prompt", "6", "text", "text", "Negative prompt"),
    opt("width", "11", "width", "int", "Output width, multiple of 16"),
    opt("height", "11", "height", "int", "Output height, multiple of 16"),
    opt("length", "11", "length", "int", "Frame count, 4n+1 (49 = about 3 s at 16 fps)"),
    opt("seed", "12", "seed", "int", "Sampler seed; pass a new value per job"),
    prefix("14"),
], [{"node": "14", "type": "video"}], timeout_s=600)

# C1 InfiniteTalk
add("c1_infinitetalk", "c1_infinitetalk_q8.json", "Talking video from photo + speech (InfiniteTalk, core node)", "C1", [
    img("portrait_image", "11", "Photo of the presenter"),
    aud("speech_audio", "9", "Speech audio (wav/mp3); also muxed into the output"),
    opt("prompt", "5", "text", "text", "Positive prompt"),
    opt("width", "12", "width", "int", "Output width, multiple of 16"),
    opt("height", "12", "height", "int", "Output height, multiple of 16"),
    opt("length", "12", "length", "int", "Frame count at 25 fps (81 = 3.24 s)"),
    opt("seed", "13", "noise_seed", "int", "Noise seed; pass a new value per job"),
    prefix("19"),
], [{"node": "19", "type": "video"}], timeout_s=1200,
    notes="Uses wav2vec2-chinese-base for Chinese speech. Peak VRAM 15.9 GB on a 16 GB card: run alone.")

# C2 S2V
add("c2_sound_to_video", "c2_wan22_s2v_q8.json", "Full-body speaking video (Wan2.2-S2V Q8_0, 10 steps)", "C2", [
    img("reference_image", "10", "Reference image of the presenter"),
    aud("speech_audio", "8", "Speech audio; also muxed into the output"),
    opt("prompt", "4", "text", "text", "Positive prompt"),
    opt("negative_prompt", "5", "text", "text", "Negative prompt"),
    opt("width", "11", "width", "int", "Output width, multiple of 16"),
    opt("height", "11", "height", "int", "Output height, multiple of 16"),
    opt("length", "11", "length", "int", "Frame count at 16 fps"),
    opt("seed", "12", "seed", "int", "Sampler seed; pass a new value per job"),
    prefix("14"),
], [{"node": "14", "type": "video"}], timeout_s=1500)

# C3 Animate
add("c3_motion_transfer", "c3_wan22_animate_int8.json", "Motion transfer onto a reference image (Wan2.2-Animate INT8 + DWPose)", "C3", [
    img("reference_image", "9", "Full-body image of the presenter"),
    {"name": "motion_video", "node": "20", "input": "video", "type": "video", "required": True,
     "description": "Video whose body motion is copied"},
    opt("prompt", "5", "text", "text", "Positive prompt"),
    opt("negative_prompt", "6", "text", "text", "Negative prompt"),
    opt("length", "11", "length", "int", "Frame count; keep equal to frame_load_cap"),
    opt("frame_load_cap", "20", "frame_load_cap", "int", "Frames read from the motion video"),
    opt("seed", "12", "seed", "int", "Sampler seed; pass a new value per job"),
    prefix("15"),
], [{"node": "15", "type": "video"}], timeout_s=600,
    notes="Width/height are fixed at 480x832 in nodes 11, 20 and 22; change all three together.")

# D1 background edit (image)
add("d1_image_background", "d1_qwen_edit_int8_background.json", "Replace the background of a photo (Qwen-Image-Edit-2509 INT8, 8 steps)", "D1", [
    img("source_image", "7", "Photo to edit"),
    opt("prompt", "9", "prompt", "text", "Edit instruction (Chinese works)"),
    opt("seed", "12", "seed", "int", "Sampler seed; pass a new value per job"),
    prefix("14"),
], [{"node": "14", "type": "image"}], timeout_s=300)

# D2 full-body reference (image)
add("d2_fullbody_reference", "d2_qwen_edit_int8_fullbody_ref.json", "Full-body reference photo from a portrait (Qwen-Image-Edit-2509 INT8)", "D2", [
    img("source_image", "7", "Portrait of the presenter"),
    opt("prompt", "9", "prompt", "text", "Description of the full-body shot"),
    opt("width", "11", "width", "int", "Output width"),
    opt("height", "11", "height", "int", "Output height"),
    opt("seed", "12", "seed", "int", "Sampler seed; pass a new value per job"),
    prefix("14"),
], [{"node": "14", "type": "image"}], timeout_s=300)


# D3 video background swap: size, frame count and fps now follow the source video, and its audio is kept.
def d3_edit(wf):
    wf["8"] = {"class_type": "VHS_VideoInfoLoaded", "inputs": {"video_info": ["1", 3]}}
    wf["4"]["inputs"]["width"] = ["8", 3]
    wf["4"]["inputs"]["height"] = ["8", 4]
    wf["5"]["inputs"]["amount"] = ["1", 1]
    wf["7"]["inputs"]["frame_rate"] = ["8", 0]
    # No audio link: VHS fails the whole job when the source has no audio track (tested). MixCut muxes audio itself.


add("d3_video_background", "d3_birefnet_video_bg_swap.json", "Replace the background of a video (BiRefNet-general matting)", "D3", [
    {"name": "source_video", "node": "1", "input": "video", "type": "video", "required": True,
     "description": "Video of the presenter; size, frame count and fps are kept"},
    img("background_image", "3", "New background; scaled and center-cropped to the video size"),
    prefix("7"),
], [{"node": "7", "type": "video"}], edit=d3_edit, timeout_s=600,
    notes="Output is silent: linking the source audio fails the job when the source has none, so MixCut copies the audio back with ffmpeg. All frames are held in RAM: about 1.2 MB per 480x832 frame, so keep clips short (a 10 s clip at 25 fps is about 0.6 GB for each copy).")

# B1 lip sync
add("b1_lipsync", "b1_latentsync_lipsync.json", "Re-sync lips of a video to new speech (LatentSync 1.6)", "B1", [
    {"name": "source_video", "node": "1", "input": "video", "type": "video", "required": True,
     "description": "Video with a clearly visible face; looped back and forth to cover the audio length"},
    aud("speech_audio", "2", "Speech audio; also muxed into the output"),
    opt("lips_expression", "4", "lips_expression", "float", "Mouth movement strength"),
    opt("inference_steps", "4", "inference_steps", "int", "Denoising steps"),
    opt("seed", "4", "seed", "int", "Seed; pass a new value per job"),
    prefix("5"),
], [{"node": "5", "type": "video"}], timeout_s=2400, exclusive=True,
    notes="Call POST /free first so LatentSync has the whole card; the node ignores /interrupt, so cancelling means restarting ComfyUI. "
          "Face detection uses InsightFace buffalo_l (non-commercial licence): blocking item before commercial release.")

manifest = {
    "_comment": "MixCut digital-human ComfyUI workflow templates (API format). Each required param is a ${name} placeholder in the template; optional params hold their default. "
                "File params name a file in ComfyUI's input folder: upload with POST /upload/image (accepts images, audio and video) and pass the returned name. "
                "Fill with render_workflow.py or the same rules in MixCut, then POST /prompt. Every template here was run end to end on 2026-11-28.",
    "version": 1,
    "comfyui": "v0.46.0",
    "templates": templates,
}
(DST / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
print("wrote", len(templates), "templates to", DST)
