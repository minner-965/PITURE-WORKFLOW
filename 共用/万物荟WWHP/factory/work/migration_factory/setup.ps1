[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$bundle = $PSScriptRoot
$systemPowerShell = Join-Path $PSHOME 'powershell.exe'
if (!(Test-Path -LiteralPath $systemPowerShell)) { $systemPowerShell = 'powershell.exe' }
$migrate = Join-Path $bundle 'project/work/migration_factory'
$marker = Join-Path $bundle '.factory-restore.json'
if ((Test-Path -LiteralPath $marker) -and !(Get-Content -Raw -Encoding UTF8 -LiteralPath $marker | ConvertFrom-Json).complete) { throw 'Extraction is incomplete. Resume Extract.cmd before setup.' }
foreach ($script in @('runtime/prepare-runtime.ps1','voice/prepare-voice.ps1')) {
    & $systemPowerShell -NoLogo -NoProfile -ExecutionPolicy Bypass -File (Join-Path $migrate $script) -BundleRoot $bundle
    if ($LASTEXITCODE -ne 0) { throw "Setup of $script returned $LASTEXITCODE." }
}
$projectPython = Join-Path $bundle 'runtime/python/python.exe'
$runner = Join-Path $migrate 'runtime/run.py'
foreach ($mode in @('--check','--verify')) {
    & $projectPython -B -X utf8 $runner $mode
    if ($LASTEXITCODE -ne 0) { throw "Rendering validation $mode returned $LASTEXITCODE." }
}
& $systemPowerShell -NoLogo -NoProfile -ExecutionPolicy Bypass -File (Join-Path $migrate 'voice/prepare-voice.ps1') -BundleRoot $bundle -Action verify
if ($LASTEXITCODE -ne 0) { throw "Voice model validation returned $LASTEXITCODE." }
$file = Join-Path $bundle 'project/AGENTS.md'
$markerText = '<!-- FACTORY-PORTABLE-CONTEXT -->'
$instructionFile = Join-Path $migrate 'project-handoff.txt'
$instructions = [IO.File]::ReadAllText($instructionFile)
if (![IO.File]::ReadAllText($file).Contains($markerText)) {
    [IO.File]::AppendAllText($file,([Environment]::NewLine + $markerText + [Environment]::NewLine + $instructions),[Text.UTF8Encoding]::new($false))
}
[IO.File]::WriteAllText((Join-Path $bundle '.factory-configured'),(Get-Date).ToString('o'))
Write-Host ('Ready. Open this project in Codex: ' + (Join-Path $bundle 'project'))
