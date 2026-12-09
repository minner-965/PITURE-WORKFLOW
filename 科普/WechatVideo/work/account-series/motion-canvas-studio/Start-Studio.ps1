param([switch]$NoOpen)
$ErrorActionPreference = 'Stop'
$studio = $PSScriptRoot
$root = (Resolve-Path (Join-Path $studio '../../..')).Path
$node = Join-Path $root '_kit\runtime\node\bin\node.exe'
$vite = Join-Path $studio 'node_modules\vite\bin\vite.js'
$url = 'http://127.0.0.1:3063'
$mutex = [Threading.Mutex]::new($false, 'Local\WechatMotionCanvasStudio3063')
$locked = $false
function Test-StudioReady {
    try {
        $health = Invoke-WebRequest -Uri "$url/__wechat-motion-canvas-health" -UseBasicParsing -TimeoutSec 2
        if ($health.Content -ne ('wechat-motion-canvas-studio-v1|' + $studio)) { return $false }
        $project = Invoke-WebRequest -Uri "$url/src/project.ts?project" -UseBasicParsing -TimeoutSec 10
        $editor = Invoke-WebRequest -Uri "$url/@id/__x00__virtual:editor" -UseBasicParsing -TimeoutSec 10
        return ($project.StatusCode -eq 200 -and $editor.StatusCode -eq 200)
    } catch { return $false }
}
try {
    $locked = $mutex.WaitOne([TimeSpan]::FromSeconds(45))
    if (!$locked) { throw 'Motion Canvas 启动超时：另一个启动操作未结束。' }
    if (!(Test-StudioReady)) {
        $listener = Get-NetTCPConnection -LocalPort 3063 -State Listen -ErrorAction SilentlyContinue
        if ($listener) { throw '端口 3063 已被其他服务占用或项目未就绪，请检查该服务。' }
        $logs = Join-Path $studio '.logs'
        [void][IO.Directory]::CreateDirectory($logs)
        $process = Start-Process -FilePath $node -ArgumentList @('"' + $vite + '"','--host','127.0.0.1','--port','3063','--strictPort') -WorkingDirectory $studio -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $logs 'server.log') -RedirectStandardError (Join-Path $logs 'error.log')
        $deadline = [DateTime]::UtcNow.AddSeconds(45)
        while (!(Test-StudioReady)) {
            if ($process.HasExited -or [DateTime]::UtcNow -ge $deadline) { throw "Motion Canvas 启动失败，请查看 $logs\error.log" }
            Start-Sleep -Milliseconds 300
        }
    }
    Write-Output $url
} finally {
    if ($locked) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}
if (!$NoOpen) { Start-Process $url }

