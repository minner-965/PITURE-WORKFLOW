param([switch]$NoOpen)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$app = Join-Path $root 'work\revision-tools\wechat-article-exporter'
$node = Join-Path $PSScriptRoot 'runtime\node\bin\node.exe'
$entry = Join-Path $app '.output\server\index.mjs'
$url = 'http://127.0.0.1:3062'
$asset = 'vendors/html-docx-js@0.3.1/html-docx.js'
$assetLength = (Get-Item -LiteralPath (Join-Path $app ".output/public/$asset")).Length

function Test-ExporterReady {
    try {
        $response = Invoke-WebRequest -Uri "$url/$asset" -Method Head -NoProxy -TimeoutSec 2
        return ([int64]$response.Headers['Content-Length'][0] -eq $assetLength)
    } catch {
        return $false
    }
}

if (!(Test-ExporterReady)) {
    $env:NITRO_HOST = '127.0.0.1'
    $env:NITRO_PORT = '3062'
    $env:PUPPETEER_EXECUTABLE_PATH = Join-Path $PSScriptRoot 'apps\Chrome\chrome.exe'
    $env:NUXT_TELEMETRY_DISABLED = '1'
    $logs = Join-Path $PSScriptRoot 'state\article-exporter'
    [void][IO.Directory]::CreateDirectory($logs)
    $process = Start-Process -FilePath $node -ArgumentList ('"{0}"' -f $entry) -WorkingDirectory $app -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $logs 'server.log') -RedirectStandardError (Join-Path $logs 'error.log')
    $deadline = [DateTime]::UtcNow.AddSeconds(30)
    while (!(Test-ExporterReady)) {
        if ($process.HasExited -or [DateTime]::UtcNow -ge $deadline) {
            throw "文章导出器启动失败，请查看 $logs\error.log"
        }
        Start-Sleep -Milliseconds 250
    }
}

Write-Output $url
if (!$NoOpen) { Start-Process $url }
