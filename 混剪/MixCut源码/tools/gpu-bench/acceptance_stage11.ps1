<#
Stage 11 acceptance items that the earlier runs did not cover (2026-11-28):
  A. "Each line produces a clip while MixCut is open, without running out of memory":
     open MixCut, then run the heaviest lines (C2 S2V, C1 InfiniteTalk, B1 LatentSync 10.5 s) while sampling
     free RAM / free commit / MixCut working set and whether MixCut's window still responds, every 2 s.
  B. InfiniteTalk with and without SageAttention, end to end (3 runs without; "with" = the 17-run median
     from the 4-hour test, same workflow and settings).
Results: tools\gpu-bench\acceptance\<stamp>\ (memory.csv, runs via results.jsonl labels, events.log).
#>
$ErrorActionPreference = 'Stop'
$Bench = $PSScriptRoot
$Repo = Split-Path (Split-Path $Bench)
$Comfy = 'D:\ComfyUI'
$Py = Join-Path $Comfy 'python_embeded\python.exe'
$stamp = Get-Date -Format 'yyyyMMdd-HHmm'
$Out = New-Item -ItemType Directory -Force -Path (Join-Path $Bench "acceptance\$stamp")
$Events = Join-Path $Out 'events.log'
function Log($m) { $line = "{0:HH:mm:ss} {1}" -f (Get-Date), $m; Add-Content -LiteralPath $Events -Value $line -Encoding UTF8; Write-Host $line }

function Stop-Comfy {
    $c = Get-NetTCPConnection -LocalPort 8188 -State Listen -ErrorAction SilentlyContinue
    if (!$c) { return }
    $p = Get-CimInstance Win32_Process -Filter "ProcessId=$($c.OwningProcess)"
    Stop-Process -Id $p.ProcessId -Force
    $parent = Get-CimInstance Win32_Process -Filter "ProcessId=$($p.ParentProcessId)" -ErrorAction SilentlyContinue
    if ($parent -and $parent.Name -eq 'cmd.exe') { Stop-Process -Id $parent.ProcessId -Force -ErrorAction SilentlyContinue }
    Start-Sleep 3
}

function Start-Comfy([bool] $Sage, [string] $LogName) {
    $cargs = @('-s', 'ComfyUI\main.py', '--windows-standalone-build', '--listen', '127.0.0.1', '--port', '8188', '--reserve-vram', '1', '--disable-auto-launch')
    if ($Sage) { $cargs += '--use-sage-attention' }
    $env:PYTHONUNBUFFERED = '1'; $env:PYTHONIOENCODING = 'utf-8'
    $env:PATH = (Join-Path $Comfy 'tools\ffmpeg') + ';' + $env:PATH
    $log = Join-Path $Out $LogName
    Start-Process -FilePath $Py -ArgumentList $cargs -WorkingDirectory $Comfy -WindowStyle Hidden -RedirectStandardOutput $log -RedirectStandardError "$log.err" | Out-Null
    $deadline = (Get-Date).AddMinutes(4)
    do { Start-Sleep 5; try { $ok = (Invoke-WebRequest http://127.0.0.1:8188/system_stats -UseBasicParsing -TimeoutSec 3).StatusCode } catch { $ok = 0 } } until ($ok -eq 200 -or (Get-Date) -gt $deadline)
    if ($ok -ne 200) { throw "ComfyUI did not start (sage=$Sage)" }
    $attn = Select-String -Path "$log.err", $log -Pattern 'Using sage attention|Using pytorch attention' -ErrorAction SilentlyContinue | Select-Object -First 1
    Log "ComfyUI up, sage=$Sage, log says: $($attn.Line)"
}

function Free { Invoke-RestMethod -Method Post http://127.0.0.1:8188/free -Body '{"unload_models":true,"free_memory":true}' -ContentType 'application/json' | Out-Null }

function Run([string] $Workflow, [int] $Runs, [string] $Label) {
    $r = & $Py -I (Join-Path $Bench 'run_workflow.py') (Join-Path $Bench "workflows\$Workflow") --runs $Runs --label $Label
    $r | Where-Object { $_ -match '^\{' } | ForEach-Object { $j = $_ | ConvertFrom-Json; Log ("{0} ok={1} {2}s vram={3}MB {4}" -f $Label, $j.ok, $j.seconds, $j.peak_vram_mb, ($j.errors -join ' ')) }
}

# Memory sampler in a separate process so it keeps sampling while run_workflow blocks.
$stopFile = Join-Path $Out 'stop.flag'
$sampler = {
    param($csv, $stop)
    "time,ram_free_gb,commit_free_gb,mixcut_ws_mb,mixcut_responding,comfy_ws_mb" | Set-Content -LiteralPath $csv -Encoding ASCII
    while (!(Test-Path -LiteralPath $stop)) {
        $os = Get-CimInstance Win32_OperatingSystem
        $m = Get-Process MixCut -ErrorAction SilentlyContinue | Select-Object -First 1
        $c = Get-NetTCPConnection -LocalPort 8188 -State Listen -ErrorAction SilentlyContinue
        $cw = if ($c) { (Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue).WorkingSet64 / 1MB } else { 0 }
        $mw = if ($m) { $m.Refresh(); $m.WorkingSet64 / 1MB } else { 0 }
        $mr = if ($m) { $m.Responding } else { 'n/a' }
        "{0:HH:mm:ss},{1:N2},{2:N2},{3:N0},{4},{5:N0}" -f (Get-Date), ($os.FreePhysicalMemory / 1MB), ($os.FreeVirtualMemory / 1MB), $mw, $mr, $cw | Add-Content -LiteralPath $csv -Encoding ASCII
        Start-Sleep 2
    }
}
$job = Start-Job -ScriptBlock $sampler -ArgumentList (Join-Path $Out 'memory.csv'), $stopFile

try {
    # A. MixCut open + heaviest lines
    $mixcut = Start-Process -FilePath (Join-Path $Repo 'publish\MixCut.exe') -PassThru
    Start-Sleep 25
    $mixcut.Refresh()
    Log "MixCut started pid=$($mixcut.Id) ws=$([int]($mixcut.WorkingSet64/1MB))MB responding=$($mixcut.Responding)"
    Free
    Run 'c2_wan22_s2v_q8.json' 1 'mixcut_open_c2'
    Free
    Run 'c1_infinitetalk_q8.json' 1 'mixcut_open_c1'
    Free
    Run 'b1_latentsync_lipsync.json' 1 'mixcut_open_b1_full'
    $mixcut.Refresh()
    Log "MixCut after heavy runs: exited=$($mixcut.HasExited) ws=$([int]($mixcut.WorkingSet64/1MB))MB responding=$($mixcut.Responding)"

    # B. InfiniteTalk without SageAttention
    Stop-Comfy
    Start-Comfy $false 'comfy_nosage.log'
    Run 'c1_infinitetalk_q8.json' 3 'nosage_c1'
}
finally {
    Stop-Comfy
    Start-Comfy $true 'comfy_restored.log'
    if ($mixcut -and !$mixcut.HasExited) { [void]$mixcut.CloseMainWindow(); Start-Sleep 10; if (!$mixcut.HasExited) { Log 'MixCut did not close on request; left running' } else { Log 'MixCut closed' } }
    New-Item -ItemType File -Path $stopFile -Force | Out-Null
    Wait-Job $job -Timeout 20 | Out-Null; Remove-Job $job -Force
    Log 'done'
}
