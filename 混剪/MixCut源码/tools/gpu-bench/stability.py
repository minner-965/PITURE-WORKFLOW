"""Unattended multi-hour stability run of the digital-human workflows on this machine.

What it does
- Restarts ComfyUI through D:\\ComfyUI\\run_mixcut.bat so its console log is known (needed to
  confirm LatentSync really loaded its VAE; the node silently falls back to random weights).
- Runs the workflows in a fixed order, round after round, until --hours have passed.
- Every 5 s writes GPU temperature / power / clocks / VRAM / throttle reasons and system RAM to
  gpu.csv with fsync, so the last state before a crash or power loss survives on disk.
- Checks every output: video files must decode end to end; one frame is saved for review.
- Watchdog: a run that exceeds its timeout, or ComfyUI not answering, triggers a ComfyUI restart
  and the loop continues. Three failed restarts in a row stop the test.
- Writes runs.jsonl as it goes and summary.json / summary.md at the end.

Usage: python -I stability.py [--hours 4]
"""
import argparse, ctypes, json, os, statistics, subprocess, threading, time, urllib.error, urllib.request, uuid
from datetime import datetime
from pathlib import Path

HOST = "http://127.0.0.1:8188"
HERE = Path(__file__).parent
COMFY = Path("D:/ComfyUI")
OUTPUT = COMFY / "ComfyUI" / "output"
FFMPEG = COMFY / "tools" / "ffmpeg" / "ffmpeg.exe"
CREATE_NO_WINDOW, DETACHED = 0x08000000, 0x00000008

# (workflow, timeout seconds, needs exclusive VRAM). Timeouts are ~4x the unlocked timings.
ORDER = [
    ("c0_wan21_i2v_q8", 600, False),
    ("c1_infinitetalk_q8", 1200, False),
    ("c2_wan22_s2v_q8", 1500, False),
    ("c3_wan22_animate_int8", 600, False),
    ("d1_qwen_edit_int8_background", 300, False),
    ("d3_birefnet_video_bg_swap", 300, False),
    ("b1s_latentsync_3s", 2400, True),
]


class MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]


def ram():
    m = MEMORYSTATUSEX()
    m.dwLength = ctypes.sizeof(m)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return round(m.ullAvailPhys / 2**30, 2), round(m.ullAvailPageFile / 2**30, 2)


def api(path, body=None, timeout=30):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(HOST + path, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def alive():
    try:
        api("/system_stats", timeout=5)
        return True
    except Exception:
        return False


class Sampler(threading.Thread):
    FIELDS = "temperature.gpu,power.draw,clocks.sm,clocks.mem,memory.used,utilization.gpu,clocks_throttle_reasons.active"

    def __init__(self, path):
        super().__init__(daemon=True)
        self.f = open(path, "a", encoding="utf-8", newline="")
        if self.f.tell() == 0:
            self.f.write("time,temp_c,power_w,sm_mhz,mem_mhz,vram_mb,util_pct,throttle,ram_free_gb,commit_free_gb\n")
        self.lock, self.window, self.stop = threading.Lock(), [], threading.Event()

    def run(self):
        while not self.stop.is_set():
            try:
                out = subprocess.run(["nvidia-smi", f"--query-gpu={self.FIELDS}", "--format=csv,noheader,nounits"],
                                     capture_output=True, text=True, timeout=20, creationflags=CREATE_NO_WINDOW).stdout.strip()
                vals = [v.strip() for v in out.split(",")]
                free, commit = ram()
                row = [datetime.now().isoformat(timespec="seconds"), *vals, str(free), str(commit)]
                self.f.write(",".join(row) + "\n")
                self.f.flush()
                os.fsync(self.f.fileno())
                with self.lock:
                    self.window.append(row)
            except Exception as e:
                self.f.write(f"{datetime.now().isoformat(timespec='seconds')},sample_error {type(e).__name__}\n")
                self.f.flush()
            self.stop.wait(5)

    def take(self):
        """Return and clear the samples gathered since the last call."""
        with self.lock:
            rows, self.window = self.window, []
        return rows


def comfy_pids():
    """Every ComfyUI python and any cmd still running run_mixcut.bat (a live cmd re-reads the .bat)."""
    ps = ("Get-CimInstance Win32_Process | Where-Object { "
          "($_.Name -eq 'python.exe' -and $_.ExecutablePath -like 'D:\\ComfyUI\\*') -or "
          "($_.Name -eq 'cmd.exe' -and $_.CommandLine -like '*run_mixcut*') } | ForEach-Object { $_.ProcessId }")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                         creationflags=CREATE_NO_WINDOW).stdout
    return [int(x) for x in out.split()]


# Same command line and environment as D:\ComfyUI\run_mixcut.bat, started without cmd so the
# console output reliably lands in our log file.
COMFY_ARGS = [str(COMFY / "python_embeded" / "python.exe"), "-s", "ComfyUI\\main.py", "--windows-standalone-build",
              "--listen", "127.0.0.1", "--port", "8188", "--use-sage-attention", "--reserve-vram", "1", "--disable-auto-launch"]


def restart_comfy(log_path):
    for _ in range(3):
        pids = comfy_pids()
        if not pids:
            break
        for pid in pids:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True, creationflags=CREATE_NO_WINDOW)
        time.sleep(5)
    if alive():
        return False  # something else still owns port 8188; refuse to test against an unknown server
    # PYTHONIOENCODING: with output redirected, Python on a Chinese Windows defaults to GBK and
    # LatentSync's print("✓ ...") raises UnicodeEncodeError, failing the whole node.
    env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8", PATH=str(COMFY / "tools" / "ffmpeg") + os.pathsep + os.environ.get("PATH", ""))
    log = open(log_path, "ab")
    subprocess.Popen(COMFY_ARGS, stdout=log, stderr=subprocess.STDOUT, cwd=str(COMFY), env=env,
                     creationflags=DETACHED | CREATE_NO_WINDOW)
    for _ in range(120):
        time.sleep(5)
        if alive():
            return True
    return False


def check_output(rel, review_dir, tag):
    """Video: must decode fully. Image: must be non-trivial. Saves one review frame."""
    path = OUTPUT / rel
    if not path.exists() or path.stat().st_size < 10_000:
        return False, f"output missing or tiny: {rel}"
    if path.suffix.lower() == ".png":
        return True, ""
    r = subprocess.run([str(FFMPEG), "-v", "error", "-i", str(path), "-f", "null", "-"], capture_output=True,
                       text=True, creationflags=CREATE_NO_WINDOW)
    if r.returncode != 0 or r.stderr.strip():
        return False, "decode error: " + r.stderr.strip()[:300]
    subprocess.run([str(FFMPEG), "-v", "error", "-y", "-ss", "1", "-i", str(path), "-frames:v", "1",
                    "-vf", "scale=240:-1", str(review_dir / f"{tag}.jpg")], capture_output=True, creationflags=CREATE_NO_WINDOW)
    return True, ""


def summarize_samples(rows):
    def col(i):
        vals = []
        for r in rows:
            try:
                vals.append(float(r[i]))
            except (ValueError, IndexError):
                pass
        return vals
    temp, power, sm, vram = col(1), col(2), col(3), col(5)
    throttles = sorted({r[7] for r in rows if len(r) > 7 and r[7] not in ("0x0000000000000000", "0x0000000000000001")})
    return {"max_temp_c": max(temp, default=None), "max_power_w": max(power, default=None),
            "min_sm_mhz_busy": min((s for s, p in zip(sm, power) if p > 100), default=None),
            "max_vram_mb": max(vram, default=None), "throttle_codes": throttles,
            "min_ram_free_gb": min(col(8), default=None), "min_commit_free_gb": min(col(9), default=None)}


def run_one(name, timeout, seed, prefix):
    wf = json.loads((HERE / "workflows" / f"{name}.json").read_text(encoding="utf-8"))
    for node in wf.values():
        for key in ("seed", "noise_seed"):
            if key in node["inputs"]:
                node["inputs"][key] = seed
        if "filename_prefix" in node["inputs"]:
            node["inputs"]["filename_prefix"] = prefix
    try:
        pid = api("/prompt", {"prompt": wf, "client_id": str(uuid.uuid4())})["prompt_id"]
    except urllib.error.HTTPError as e:  # ComfyUI explains validation failures in the body
        return {"ok": False, "seconds": 0, "errors": ["prompt rejected: " + e.read().decode("utf-8", "replace")[:400]], "hang": False}
    start = time.time()
    while time.time() - start < timeout:
        time.sleep(3)
        try:
            hist = api(f"/history/{pid}", timeout=30)
        except Exception:
            if not alive():
                return {"ok": False, "seconds": round(time.time() - start, 1), "errors": ["ComfyUI stopped responding"], "hang": True}
            continue
        if pid in hist and hist[pid].get("status", {}).get("completed") is not None:
            entry = hist[pid]
            status = entry["status"]
            outs = [f"{x.get('subfolder', '')}/{x['filename']}" for o in entry.get("outputs", {}).values()
                    for k in ("gifs", "images", "videos") for x in o.get(k, [])]
            errs = [m[1].get("exception_message", "")[:300] for m in status.get("messages", []) if m[0] == "execution_error"]
            return {"ok": status.get("status_str") == "success", "seconds": round(time.time() - start, 1),
                    "outputs": outs, "errors": errs, "hang": False}
    return {"ok": False, "seconds": timeout, "errors": [f"timeout after {timeout}s"], "hang": True}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=float, default=4.0)
    a = ap.parse_args()
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    out = HERE / "stability" / stamp
    review = out / "frames"
    review.mkdir(parents=True, exist_ok=True)
    comfy_log = Path(f"D:/ComfyUI_dl/stability_comfy_{stamp}.log")
    runs_path = out / "runs.jsonl"
    events = open(out / "events.log", "a", encoding="utf-8")

    def event(msg):
        events.write(f"{datetime.now().isoformat(timespec='seconds')} {msg}\n")
        events.flush()
        os.fsync(events.fileno())

    # Keep the machine from sleeping while this process runs (ES_CONTINUOUS | ES_SYSTEM_REQUIRED).
    # This changes no power settings and ends automatically when the process exits.
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)
    sampler = Sampler(out / "gpu.csv")
    sampler.start()
    event(f"start hours={a.hours} order={[o[0] for o in ORDER]}")
    if not restart_comfy(comfy_log):
        event("ComfyUI did not come up; abort")
        return
    event("ComfyUI ready")
    restarts = consecutive_bad_restarts = 0
    deadline = time.time() + a.hours * 3600
    cycle, base_seed = 0, int(time.time())
    while time.time() < deadline:
        cycle += 1
        for name, timeout, exclusive in ORDER:
            if time.time() >= deadline:
                break
            if exclusive:
                try:
                    api("/free", {"unload_models": True, "free_memory": True})
                    time.sleep(5)
                except Exception:
                    pass
            log_mark = comfy_log.stat().st_size if comfy_log.exists() else 0
            sampler.take()
            started = datetime.now().isoformat(timespec="seconds")
            try:
                res = run_one(name, timeout, base_seed + cycle, f"stability/{stamp}/c{cycle:02d}_{name}")
            except Exception as e:
                res = {"ok": False, "seconds": 0, "errors": [f"{type(e).__name__}: {e}"], "hang": not alive()}
            res.update({"cycle": cycle, "workflow": name, "started": started, **summarize_samples(sampler.take())})
            if res["ok"]:
                for i, rel in enumerate(res.get("outputs", [])):
                    good, why = check_output(rel, review, f"c{cycle:02d}_{name}_{i}")
                    if not good:
                        res["ok"] = False
                        res["errors"].append(why)
            if name.startswith("b1") and res["ok"]:
                with open(comfy_log, "rb") as f:
                    f.seek(log_mark)
                    text = f.read().decode("utf-8", "replace")
                res["vae_loaded"] = "Successfully loaded VAE" in text
                if not res["vae_loaded"]:
                    res["ok"] = False
                    res["errors"].append("LatentSync did not log a successful VAE load (random-weight fallback)")
            with open(runs_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(res, ensure_ascii=False) + "\n")
                f.flush()
                os.fsync(f.fileno())
            event(f"cycle {cycle} {name} ok={res['ok']} {res['seconds']}s max_temp={res['max_temp_c']}")
            if exclusive:
                try:
                    api("/free", {"unload_models": True, "free_memory": True})
                except Exception:
                    pass
            if res.get("hang") or not alive():
                restarts += 1
                event(f"restarting ComfyUI (restart #{restarts})")
                if restart_comfy(comfy_log):
                    consecutive_bad_restarts = 0
                    event("ComfyUI back")
                else:
                    consecutive_bad_restarts += 1
                    event("ComfyUI restart failed")
                    if consecutive_bad_restarts >= 3:
                        event("three failed restarts in a row; stopping")
                        deadline = 0
                        break
    sampler.stop.set()
    write_summary(out, runs_path, restarts, a.hours)
    event("done")


def write_summary(out, runs_path, restarts, hours):
    runs = [json.loads(l) for l in open(runs_path, encoding="utf-8")] if runs_path.exists() else []
    per = {}
    for r in runs:
        per.setdefault(r["workflow"], []).append(r)
    table = {}
    for name, rs in per.items():
        ok = [r["seconds"] for r in rs if r["ok"]]
        table[name] = {"runs": len(rs), "ok": len(ok), "median_s": statistics.median(ok) if ok else None,
                       "min_s": min(ok, default=None), "max_s": max(ok, default=None),
                       "first_s": ok[0] if ok else None, "last_s": ok[-1] if ok else None,
                       "errors": sorted({e for r in rs for e in r.get("errors", [])})}
    allrows = runs
    summary = {"hours": hours, "runs": len(runs), "ok": sum(r["ok"] for r in runs), "restarts": restarts,
               "max_temp_c": max((r["max_temp_c"] for r in allrows if r.get("max_temp_c") is not None), default=None),
               "max_power_w": max((r["max_power_w"] for r in allrows if r.get("max_power_w") is not None), default=None),
               "throttle_codes": sorted({c for r in allrows for c in r.get("throttle_codes", [])}),
               "min_commit_free_gb": min((r["min_commit_free_gb"] for r in allrows if r.get("min_commit_free_gb") is not None), default=None),
               "workflows": table}
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    lines = [f"# 稳定性测试 {out.name}", "",
             f"计划时长 {hours} 小时；共 {summary['runs']} 次运行，成功 {summary['ok']} 次；ComfyUI 重启 {restarts} 次。",
             f"显卡最高温度 {summary['max_temp_c']} °C，最高功耗 {summary['max_power_w']} W，降频代码 {summary['throttle_codes'] or '无'}，"
             f"最低剩余可提交内存 {summary['min_commit_free_gb']} GB。", "",
             "| 工作流 | 次数 | 成功 | 中位耗时 s | 最快 | 最慢 | 首轮 | 末轮 | 错误 |", "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for name, t in table.items():
        lines.append(f"| {name} | {t['runs']} | {t['ok']} | {t['median_s']} | {t['min_s']} | {t['max_s']} | {t['first_s']} | {t['last_s']} | {'; '.join(t['errors']) or '—'} |")
    (out / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
