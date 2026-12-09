"""Check every benchmark workflow against the running ComfyUI before a long run.

Catches the failure modes we actually hit: a node class that is not installed, a model/input
file that a combo input names but ComfyUI cannot see, and weights that custom nodes load by
themselves (LatentSync VAE / InsightFace / DWPose / BiRefNet), which ComfyUI's API cannot list.

Usage: python -I preflight.py [workflow.json ...]   (default: every file in workflows/)
Exit code 0 = all clear, 1 = something is missing (details printed).
"""
import json, sys, urllib.request
from pathlib import Path

HOST = "http://127.0.0.1:8188"
HERE = Path(__file__).parent

# Files that custom nodes open directly from disk; a missing one either fails late or, for the
# LatentSync VAE, silently falls back to random weights (garbled mouth area).
NODE_FILES = {
    "LatentSyncNode": [
        "D:/ComfyUI_models/latentsync/latentsync_unet.pt",
        "D:/ComfyUI_models/latentsync/whisper/tiny.pt",
        "D:/ComfyUI_models/latentsync/vae/config.json",
        "D:/ComfyUI_models/latentsync/vae/diffusion_pytorch_model.safetensors",
        "D:/ComfyUI_models/latentsync/auxiliary/models/buffalo_l/det_10g.onnx",
        "D:/ComfyUI_models/latentsync/auxiliary/models/buffalo_l/2d106det.onnx",
        "D:/ComfyUI/checkpoints/vae/config.json",  # junction the node resolves relative to the ComfyUI cwd
        "D:/ComfyUI/ComfyUI/custom_nodes/ComfyUI-LatentSyncWrapper/checkpoints/vae/config.json",
        "D:/ComfyUI/tools/ffmpeg/ffmpeg.exe",
    ],
    "DWPreprocessor": [
        "D:/ComfyUI/ComfyUI/custom_nodes/comfyui_controlnet_aux/ckpts/yzd-v/DWPose/yolox_l.onnx",
        "D:/ComfyUI/ComfyUI/custom_nodes/comfyui_controlnet_aux/ckpts/hr16/DWPose-TorchScript-BatchSize5/dw-ll_ucoco_384_bs5.torchscript.pt",
    ],
    "BiRefNetRMBG": ["D:/ComfyUI/ComfyUI/models/RMBG/BiRefNet/BiRefNet-general.safetensors"],
}


def object_info():
    with urllib.request.urlopen(HOST + "/object_info", timeout=60) as r:
        return json.loads(r.read())


def combo_options(spec):
    """Return the option list of a combo input, or None for non-combo inputs."""
    if not spec:
        return None
    first = spec[0]
    if isinstance(first, list):
        return first
    if first == "COMBO" and len(spec) > 1 and isinstance(spec[1], dict):
        return spec[1].get("options")
    return None


def check(path, info):
    wf = json.loads(Path(path).read_text(encoding="utf-8"))
    problems = []
    for nid, node in wf.items():
        cls = node["class_type"]
        if cls not in info:
            problems.append(f"node {nid}: class {cls} is not installed")
            continue
        spec = {**info[cls]["input"].get("required", {}), **info[cls]["input"].get("optional", {})}
        for key, val in node["inputs"].items():
            if isinstance(val, list):  # link to another node
                if str(val[0]) not in wf:
                    problems.append(f"node {nid}.{key}: links to missing node {val[0]}")
                continue
            s = spec.get(key)
            if s and len(s) > 1 and isinstance(s[1], dict) and isinstance(val, (int, float)) and not isinstance(val, bool):
                lo, hi = s[1].get("min"), s[1].get("max")
                if (lo is not None and val < lo) or (hi is not None and val > hi):
                    problems.append(f"node {nid} {cls}.{key} = {val} outside [{lo}, {hi}]")
            opts = combo_options(s)
            if opts and isinstance(val, str) and val not in opts and not (
                    key in ("format", "mode") and val):  # dynamic combos accept values not listed here
                problems.append(f"node {nid} {cls}.{key} = {val!r} not available")
        for f in NODE_FILES.get(cls, []):
            if not Path(f).exists():
                problems.append(f"node {nid} {cls}: required file missing {f}")
    return problems


def main():
    files = [Path(p) for p in sys.argv[1:]] or sorted((HERE / "workflows").glob("*.json"))
    info = object_info()
    bad = 0
    for f in files:
        problems = check(f, info)
        print(("OK   " if not problems else "FAIL ") + f.name)
        for p in problems:
            print("     - " + p)
        bad += bool(problems)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
