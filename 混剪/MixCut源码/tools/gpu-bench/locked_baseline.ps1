<#
Unlocked-vs-locked comparison, locked half (plan section 3.4: every item 3 runs, median).
Run it on a boot WITHOUT the unlock USB stick, with ComfyUI started from D:\ComfyUI\run_mixcut.bat.
Unattended, about 1 hour. Results go to results.jsonl with label "locked_r3" (and "locked_matmul").

  powershell -ExecutionPolicy Bypass -File tools\gpu-bench\locked_baseline.ps1

It stops right away if the card measures as unlocked (FP16 above 60 TFLOPS), so running it on the
wrong boot costs nothing.
#>
$ErrorActionPreference = 'Stop'
$Bench = $PSScriptRoot
$Py = 'D:\ComfyUI\python_embeded\python.exe'

$m = (& $Py -I (Join-Path $Bench 'matmul_bench.py') --label locked_matmul | Select-Object -Last 1) | ConvertFrom-Json
Write-Host ("FP16 {0} TFLOPS, BF16 {1}, TF32 {2}, FP32 {3}, INT8 {4} TOPS" -f $m.fp16_tflops, $m.bf16_tflops, $m.tf32_tflops, $m.fp32_tflops, $m.int8_tops)
if ($m.fp16_tflops -gt 60) { throw "The card is unlocked on this boot (FP16 $($m.fp16_tflops) TFLOPS). Boot once without the USB stick and run again." }

try { Invoke-WebRequest http://127.0.0.1:8188/system_stats -UseBasicParsing -TimeoutSec 5 | Out-Null }
catch { throw 'ComfyUI is not running. Start D:\ComfyUI\run_mixcut.bat first.' }

& $Py -I (Join-Path $Bench 'preflight.py')
if ($LASTEXITCODE -ne 0) { throw 'preflight failed; fix the reported items first' }

function Free { Invoke-RestMethod -Method Post http://127.0.0.1:8188/free -Body '{"unload_models":true,"free_memory":true}' -ContentType 'application/json' | Out-Null }
# Same order and workflows as the unlocked runs; the first run of each line includes model loading,
# so the median of 3 is the steady-state figure.
foreach ($wf in 'c0_wan21_i2v_q8', 'c1_infinitetalk_q8', 'c2_wan22_s2v_q8', 'c3_wan22_animate_int8', 'd1_qwen_edit_int8_background', 'd3_birefnet_video_bg_swap', 'b1_latentsync_lipsync') {
    Free
    Write-Host "== $wf x3"
    & $Py -I (Join-Path $Bench 'run_workflow.py') (Join-Path $Bench "workflows\$wf.json") --runs 3 --label locked_r3 | Select-Object -Last 3
}
Write-Host 'Done. Results: tools\gpu-bench\results.jsonl, label locked_r3 / locked_matmul.'
