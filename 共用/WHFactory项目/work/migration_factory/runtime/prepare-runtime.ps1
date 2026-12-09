param([Alias('BundleRoot')][string]$Root = (Join-Path $PSScriptRoot '..\..\..\..'))
$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path -LiteralPath $Root).Path
$python = Join-Path $Root 'runtime\python\python.exe'
& $python -B -X utf8 (Join-Path $PSScriptRoot 'prepare.py') --root $Root
exit $LASTEXITCODE
