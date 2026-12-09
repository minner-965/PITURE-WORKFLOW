"""Run one ComfyUI API-format workflow and record wall time, peak VRAM and output files.

Usage: python -I run_workflow.py workflows/c0_wan21_i2v_q8.json [--label baseline] [--runs 1]
Results are appended to results.jsonl next to this script. Only talks to 127.0.0.1:8188.
"""
import argparse, json, subprocess, threading, time, uuid, urllib.request
from datetime import datetime
from pathlib import Path

HOST = "http://127.0.0.1:8188"


def call(path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(HOST + path, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read() or b"{}")


def gpu_sample():
    out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,power.draw,clocks.sm",
                          "--format=csv,noheader,nounits"], capture_output=True, text=True).stdout
    mem, power, clock = (float(x) for x in out.strip().split(","))
    return mem, power, clock


def run_once(workflow, label, name):
    peak = {"vram_mb": 0.0, "power_w": 0.0, "sm_mhz": 0.0}
    stop = threading.Event()

    def sampler():
        while not stop.is_set():
            try:
                m, p, c = gpu_sample()
                peak["vram_mb"], peak["power_w"], peak["sm_mhz"] = max(peak["vram_mb"], m), max(peak["power_w"], p), max(peak["sm_mhz"], c)
            except Exception:
                pass
            stop.wait(1)

    threading.Thread(target=sampler, daemon=True).start()
    start = time.time()
    pid = call("/prompt", {"prompt": workflow, "client_id": str(uuid.uuid4())})["prompt_id"]
    while True:
        hist = call(f"/history/{pid}")
        if pid in hist:
            break
        time.sleep(2)
    elapsed = time.time() - start
    stop.set()
    entry = hist[pid]
    status = entry.get("status", {})
    outputs = [f"{x.get('subfolder','')}/{x['filename']}" for o in entry.get("outputs", {}).values()
               for key in ("gifs", "images", "videos") for x in o.get(key, [])]
    errors = [m[1].get("exception_message", "") for m in status.get("messages", []) if m[0] == "execution_error"]
    return {"time": datetime.now().isoformat(timespec="seconds"), "workflow": name, "label": label,
            "ok": status.get("status_str") == "success", "seconds": round(elapsed, 1),
            "peak_vram_mb": peak["vram_mb"], "peak_power_w": peak["power_w"], "peak_sm_mhz": peak["sm_mhz"],
            "outputs": outputs, "errors": errors}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("workflow")
    ap.add_argument("--label", default="baseline")
    ap.add_argument("--runs", type=int, default=1)
    a = ap.parse_args()
    wf_path = Path(a.workflow)
    workflow = json.loads(wf_path.read_text(encoding="utf-8"))
    results = Path(__file__).with_name("results.jsonl")
    base_seed = int(time.time())
    for i in range(a.runs):
        # A new seed per run stops ComfyUI from returning the cached result of an identical prompt.
        for node in workflow.values():
            for key in ("seed", "noise_seed"):
                if key in node.get("inputs", {}):
                    node["inputs"][key] = base_seed + i
        r = run_once(workflow, a.label, wf_path.stem)
        r["run"] = i + 1
        print(json.dumps(r, ensure_ascii=False), flush=True)
        with results.open("a", encoding="utf-8") as f:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
