param(
    [Parameter(Mandatory=$true)][string]$MixCutCli,
    [Parameter(Mandatory=$true)][string]$StatusPath,
    [switch]$IncludeSubmissions
)

$ErrorActionPreference = 'Stop'
$env:PYTHONIOENCODING = 'utf-8'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$OutputEncoding = [Console]::OutputEncoding
$requestPath = Join-Path ([IO.Path]::GetTempPath()) ("mixcut-feishu-abandon-" + [guid]::NewGuid() + ".json")
$statusTemp = "$StatusPath.$PID.tmp"
$failed = $false
try {
    $request = @{ action = 'v2-feishu-sync' }
    if ($IncludeSubmissions) {
        $request.submissions_only = $true
    } else {
        $request.abandonments_only = $true
    }
    [IO.File]::WriteAllText($requestPath, ($request | ConvertTo-Json -Compress))
    $output = & $MixCutCli content request $requestPath
    if ($LASTEXITCODE -ne 0) {
        throw "MixCut CLI returned exit code $LASTEXITCODE"
    }
    $result = ($output | ConvertFrom-Json).result
    $disabled = $result.settings.enabled -eq $false
    $failed = -not $disabled -and $result.ok -ne $true
    $status = [ordered]@{
        checked_at = [DateTimeOffset]::UtcNow.ToString('o')
        ok = -not $failed
        disabled = $disabled
        abandonment = $result.abandonment
        message = if ($failed) { $result.message } else { '' }
    }
}
catch {
    $failed = $true
    $status = [ordered]@{
        checked_at = [DateTimeOffset]::UtcNow.ToString('o')
        ok = $false
        message = "MixCut Feishu reconciliation failed ($($_.Exception.GetType().Name))"
    }
}
finally {
    Remove-Item -LiteralPath $requestPath -ErrorAction SilentlyContinue
}
try {
    $status | ConvertTo-Json -Depth 12 | Set-Content -LiteralPath $statusTemp -Encoding UTF8
    if ([IO.File]::Exists($StatusPath)) {
        [IO.File]::Replace($statusTemp, $StatusPath, "$statusTemp.bak")
    } else {
        [IO.File]::Move($statusTemp, $StatusPath)
    }
} finally {
    if ([IO.File]::Exists("$statusTemp.bak")) {
        Remove-Item -LiteralPath "$statusTemp.bak"
    }
    if ([IO.File]::Exists($statusTemp)) {
        Remove-Item -LiteralPath $statusTemp
    }
}
if ($failed) { exit 1 }
