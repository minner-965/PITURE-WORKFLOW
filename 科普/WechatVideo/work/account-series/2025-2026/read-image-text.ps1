param([Parameter(Mandatory)][string]$Folder,[Parameter(Mandatory)][string]$Post)
$ErrorActionPreference='Stop'
if(!(Get-ChildItem -LiteralPath $Folder -Filter 'slide-*.png' -File -ErrorAction SilentlyContinue)){return}
. (Join-Path $PSScriptRoot '../../project-tools.ps1')
$python=$projectPython
$env:PYTHONUTF8='1'
& $python (Join-Path $PSScriptRoot 'ocr_public.py') $Folder $Post
if($LASTEXITCODE){throw 'The displayed article image could not be transcribed.'}
