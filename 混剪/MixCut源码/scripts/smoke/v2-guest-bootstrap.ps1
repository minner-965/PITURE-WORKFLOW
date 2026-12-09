$ErrorActionPreference='Stop'
$env:MIXCUT_DATA_ROOT='C:\UatRoot'; $env:MIXCUT_CONTENT_DATA='C:\UatContent'; $env:MIXCUT_CONTENT_RULES='C:\UatRoot\forbidden_words.json'; $env:MIXCUT_CONTENT_LOCAL_MODEL_DIR='C:\Model'; $env:PATH='C:\Evidence;C:\App\bin;'+$env:PATH
if (Test-Path 'C:\Dotnet\dotnet.exe') { $env:DOTNET_ROOT='C:\Dotnet'; $env:PATH='C:\Dotnet;'+$env:PATH }
New-Item -ItemType Directory -Force C:\UatRoot,C:\UatContent | Out-Null
if(!(Test-Path C:\UatRoot\sidecar\current.txt)) { $p=Start-Process powershell.exe -ArgumentList '-NoProfile -ExecutionPolicy Bypass -File C:\App\sidecar\setup.ps1 -Root C:\UatRoot\sidecar' -Wait -PassThru -WindowStyle Hidden -RedirectStandardOutput C:\Evidence\sidecar.stdout -RedirectStandardError C:\Evidence\sidecar.stderr; if($p.ExitCode -ne 0){throw "sidecar exit $($p.ExitCode)"} }
if(!(Test-Path C:\UatContent\content.sqlite3)){ $id=(Get-Content C:\UatRoot\sidecar\current.txt -Raw).Trim(); $python="C:\UatRoot\sidecar\releases\$id\venv\Scripts\python.exe"; & $python -B -X utf8 C:\Smoke\v2-load-fixture.py C:\App\Resources\Brand C:\Fixture\fixture.json; if($LASTEXITCODE -ne 0){throw 'fixture failed'} }
& C:\Smoke\v2-guest-runner.ps1 -EvidenceDirectory C:\Evidence -GuestScript C:\Evidence\guest.ps1 -DataRoot C:\UatRoot -ContentData C:\UatContent -ModelDirectory C:\Model -BinDirectory C:\App\bin
