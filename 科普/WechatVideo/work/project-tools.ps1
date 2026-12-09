# Prefer the pinned Windows tools when this workspace has been restored from a transfer.
$projectKit = Join-Path (Split-Path $PSScriptRoot) '_kit'
$pcTools = Join-Path $projectKit 'runtime'
if (Test-Path -LiteralPath (Join-Path $pcTools 'python/python.exe')) {
    $env:WANWUHUI_RUNTIME = $pcTools
    $env:HYPERFRAMES_BROWSER_PATH = Join-Path $projectKit 'apps/Chrome/chrome.exe'
    $env:PATH = ((Join-Path $pcTools 'node/bin'), (Join-Path $pcTools 'native/powershell'), (Join-Path $pcTools 'native/git/cmd'), $env:PATH) -join ';'
} else {
    $pcTools = Join-Path $env:USERPROFILE '.cache/codex-runtimes/codex-primary-runtime/dependencies'
}
$projectPython = Join-Path $pcTools 'python/python.exe'
$projectPowerShell = Join-Path $pcTools 'native/powershell/pwsh.exe'
