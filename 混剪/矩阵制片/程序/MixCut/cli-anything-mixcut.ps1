$ErrorActionPreference = 'Stop'
$install = $PSScriptRoot
if ($args.Count -gt 0 -and $args[0] -eq 'setup') {
    & (Join-Path $install 'MixCut.CliBridge.exe') --setup @($args | Select-Object -Skip 1)
    exit $LASTEXITCODE
}
$settingsFile = if ($env:MIXCUT_PATHS_FILE) { $env:MIXCUT_PATHS_FILE } else { Join-Path $env:LOCALAPPDATA 'MixCut\paths.json' }
$paths = if (Test-Path -LiteralPath $settingsFile) { Get-Content -LiteralPath $settingsFile -Raw -Encoding UTF8 | ConvertFrom-Json } else { $null }
$dataRoot = if ($env:MIXCUT_DATA_ROOT) { $env:MIXCUT_DATA_ROOT } elseif ($paths -and $paths.data_root) { $paths.data_root } else { Join-Path $env:APPDATA 'MixCut' }
$pointer = Join-Path $dataRoot 'sidecar\current.txt'
$python = if ($paths -and $paths.studio_python) { $paths.studio_python } else { $null }
if ((-not $python -or -not (Test-Path -LiteralPath $python)) -and (Test-Path -LiteralPath $pointer)) {
    $release = (Get-Content -LiteralPath $pointer -Raw).Trim()
    if ($release -match '^[a-f0-9]{16}$') { $python = Join-Path $dataRoot "sidecar\releases\$release\venv\Scripts\python.exe" }
}
if ((-not $python -or -not (Test-Path -LiteralPath $python)) -and $paths -and $paths.workspace) { $python = Join-Path $paths.workspace '万物荟\WWHP\tools\studio-python\python.exe' }
if (-not $python -or -not (Test-Path -LiteralPath $python -PathType Leaf)) { [Console]::Error.WriteLine('Python is unavailable. Run cli-anything-mixcut setup check and install the publishing component.'); exit 1 }
$env:MIXCUT_CLI_BRIDGE = Join-Path $install 'MixCut.CliBridge.exe'
$env:DOTNET_ROOT = $install
$env:PYTHONPATH = Join-Path $install 'agent-harness'
& $python -m cli_anything.mixcut.mixcut_cli @args
exit $LASTEXITCODE
