param([Alias('BundleRoot')][string]$Root = (Join-Path $PSScriptRoot '..\..\..\..'), [string]$ProgramPath)
$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path -LiteralPath $Root).Path
$store = Join-Path $Root 'runtime\mixcut-store'
$program = if ($ProgramPath) { $ProgramPath } else { Join-Path $Root 'runtime\MixCut\MixCut.exe' }
if (-not (Test-Path -LiteralPath $program) -or -not (Test-Path -LiteralPath (Join-Path $store 'mixcut.db'))) {
    throw "Missing packaged MixCut or project database."
}
$python = Join-Path $Root 'runtime\python\python.exe'
& $python -B -X utf8 (Join-Path $PSScriptRoot 'prepare.py') --root $Root
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$anchors = @((Join-Path ([Environment]::GetFolderPath('ApplicationData')) 'MixCut'),
             (Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'MixCut'))
foreach ($anchor in $anchors) {
    $pointer = Join-Path $anchor 'data-root.txt'
    if (Test-Path -LiteralPath (Join-Path $anchor 'pending-migration.json')) {
        throw "Existing MixCut has a pending data migration: $anchor"
    }
    if (Test-Path -LiteralPath $pointer) {
        if ((Get-Content -LiteralPath $pointer -Raw -Encoding UTF8).Trim() -ne $store) {
            throw "This Windows account already has an active MixCut store. See runtime guide before switching."
        }
    } elseif (Test-Path -LiteralPath (Join-Path $anchor 'mixcut.db')) {
        throw "This account already has a MixCut database. The packaged editor was not selected; see runtime guide."
    }
}
$pointer = Join-Path $anchors[0] 'data-root.txt'
if (-not (Test-Path -LiteralPath $pointer)) {
    [IO.Directory]::CreateDirectory($anchors[0]) | Out-Null
    [IO.File]::WriteAllText($pointer,$store,[Text.UTF8Encoding]::new($false))
}
& $program
