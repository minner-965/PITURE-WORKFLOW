"""4096^3 matrix-multiply throughput, the numbers the plan (section 3.4) compares locked vs unlocked.

Usage: D:\\ComfyUI\\python_embeded\\python.exe -I matmul_bench.py [--label NAME] [--quick]
  --quick  FP16 only (about 3 s): used to tell whether the card is unlocked this boot (about 76 vs 45 TFLOPS).
Prints one JSON line and appends it to results.jsonl next to this script.
"""
import json, statistics, sys, time
from pathlib import Path

import torch

N = 4096
HERE = Path(__file__).parent


def tflops(dtype, tf32=False, iters=50):
    torch.backends.cuda.matmul.allow_tf32 = tf32
    if dtype == torch.int8:
        a = torch.randint(-64, 64, (N, N), device="cuda", dtype=torch.int8)
        b = torch.randint(-64, 64, (N, N), device="cuda", dtype=torch.int8).t().contiguous().t()
        op = lambda: torch._int_mm(a, b)
    else:
        a = torch.randn(N, N, device="cuda", dtype=dtype)
        b = torch.randn(N, N, device="cuda", dtype=dtype)
        op = lambda: a @ b
    for _ in range(5):
        op()
    torch.cuda.synchronize()
    runs = []
    for _ in range(3):  # 3 runs, median (plan section 3.4)
        t0 = time.perf_counter()
        for _ in range(iters):
            op()
        torch.cuda.synchronize()
        runs.append(2 * N ** 3 * iters / (time.perf_counter() - t0) / 1e12)
    return round(statistics.median(runs), 1)


def main():
    args = sys.argv[1:]
    label = args[args.index("--label") + 1] if "--label" in args else "matmul"
    quick = "--quick" in args
    res = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "workflow": "matmul_4096", "label": label,
           "gpu": torch.cuda.get_device_name(0), "torch": torch.__version__,
           "fp16_tflops": tflops(torch.float16)}
    if not quick:
        res["bf16_tflops"] = tflops(torch.bfloat16)
        res["tf32_tflops"] = tflops(torch.float32, tf32=True)
        res["fp32_tflops"] = tflops(torch.float32, iters=10)
        res["int8_tops"] = tflops(torch.int8)
    line = json.dumps(res, ensure_ascii=False)
    print(line)
    with open(HERE / "results.jsonl", "a", encoding="utf-8") as f:
        f.write(line + "\n")


if __name__ == "__main__":
    main()
