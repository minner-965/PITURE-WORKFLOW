param([long]$ReaderHandle=985284,[switch]$ProducerOnly)
$ErrorActionPreference='Stop'
$scope=$PSScriptRoot
. (Join-Path $PSScriptRoot '../../project-tools.ps1')
$python=$projectPython
$powershell=(Get-Command pwsh -ErrorAction SilentlyContinue).Source
if(!$powershell){$powershell=Join-Path $env:USERPROFILE '.cache/codex-runtimes/codex-primary-runtime/dependencies/native/powershell/pwsh.exe'}
$work=(Resolve-Path (Join-Path $scope '../..')).Path
$env:PYTHONUTF8='1'
$env:PYTHONPATH=Join-Path $work 'revision-tools/pylib'
function LiveScript([string]$name){
    $full=[IO.Path]::Combine($scope,$name)
    @(Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pwsh.exe'" -ErrorAction SilentlyContinue |
        Where-Object {$_.ProcessId -ne $PID -and $_.CommandLine -and $_.CommandLine.Contains($full) -and $_.CommandLine -notmatch 'Get-CimInstance'})
}
$collector='collect-series.ps1'
$producer='run_batch.py'
if(!$ProducerOnly -and !(LiveScript $collector)){
    $null=Start-Process -FilePath $powershell -WindowStyle Hidden -ArgumentList @('-NoProfile','-NonInteractive','-File',('"'+(Join-Path $scope $collector)+'"'),'-Handle',$ReaderHandle) -RedirectStandardOutput (Join-Path $scope 'collect.log') -RedirectStandardError (Join-Path $scope 'collect-error.log') -PassThru
}
if(!(LiveScript $producer)){
    $null=Start-Process -FilePath $python -WindowStyle Hidden -ArgumentList @('-u',('"'+(Join-Path $scope $producer)+'"')) -RedirectStandardOutput (Join-Path $scope 'production.log') -RedirectStandardError (Join-Path $scope 'production-error.log') -PassThru
}
