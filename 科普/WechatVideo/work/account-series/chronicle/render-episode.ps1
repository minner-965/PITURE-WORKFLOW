param([Parameter(Mandatory)][ValidateSet('002','003')][string]$Episode)
$ErrorActionPreference='Stop'
$dir=Join-Path $PSScriptRoot $Episode
$film=Join-Path $dir 'film'
$work=(Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
. (Join-Path $PSScriptRoot '../../project-tools.ps1')
$python=$projectPython
$env:PYTHONPATH=(Resolve-Path (Join-Path $work 'revision-tools/pylib')).Path
$env:PYTHONUTF8='1'
$env:HF_STATIC_DEDUP='false'
$env:HYPERFRAMES_NO_TELEMETRY='1'
$cli=Join-Path $work 'hyperframes-tools/hyperframes.ps1'
& $python (Join-Path $PSScriptRoot 'finish-audio.py') $dir *> (Join-Path $dir 'build.log')
if($LASTEXITCODE -ne 0){throw 'Audio and caption build failed. See build.log.'}
& $cli check $film --json *> (Join-Path $dir 'check.log')
$latest=Get-ChildItem (Join-Path $film '.hyperframes/artifacts/checks') -File | Sort-Object LastWriteTime -Descending | Select-Object -First 1
if(!$latest){throw 'Missing HyperFrames check report'}
$report=Get-Content $latest.FullName -Raw -Encoding utf8|ConvertFrom-Json
$errors=($report.PSObject.Properties.Value|ForEach-Object {$_.errorCount}|Measure-Object -Sum).Sum
if($errors -gt 0){throw "HyperFrames reported $errors errors. See check.log."}
$port=3050+[int]$Episode
$startArgs=@('-NoProfile','-File',$cli,'preview',$film,'--port',$port,'--foreground','--no-open')
$preview=Start-Process -FilePath (Get-Command pwsh).Source -ArgumentList $startArgs -WindowStyle Hidden -RedirectStandardOutput (Join-Path $dir 'preview.log') -RedirectStandardError (Join-Path $dir 'preview-error.log') -PassThru
& $cli snapshot $film --review *> (Join-Path $dir 'review.log')
if($LASTEXITCODE -ne 0){throw 'Review snapshots failed. See review.log.'}
$release=Join-Path (Split-Path $work) 'outputs/公众号系列/检验检疫与跨境电商'
$sub=Get-ChildItem -LiteralPath $release -Filter "$Episode-*.srt" | Select-Object -First 1
if(!$sub){throw 'No matching episode subtitle file'}
$target=[IO.Path]::ChangeExtension($sub.FullName,'.mp4')
& $cli render $film --quality delivery --workers 2 -o $target *> (Join-Path $dir 'render.log')
if($LASTEXITCODE -ne 0){throw 'Render failed. See render.log.'}
& $python (Join-Path $PSScriptRoot 'verify-film.py') $dir $target *> (Join-Path $dir 'verify.log')
if($LASTEXITCODE -ne 0){throw 'Encoded file verification failed. See verify.log.'}
Get-Content -LiteralPath (Join-Path $dir 'verify.log') -Tail 1
