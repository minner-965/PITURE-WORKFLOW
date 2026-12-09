param(
    [Parameter(Mandatory)][string]$TextFile,
    [Parameter(Mandatory)][string]$OutDir,
    [string]$Instruct='Speak natural Mandarin as if explaining something to a colleague. Use warm, lightly varied intonation, clear consonants and brief pauses between ideas. Ask questions with genuine curiosity.'
)
$ErrorActionPreference='Stop'
$inputFile=(Resolve-Path -LiteralPath $TextFile).Path
if(!([IO.File]::ReadAllText($inputFile,[Text.Encoding]::UTF8)).Trim()){throw '旁白稿为空。'}
$model=Join-Path $PSScriptRoot 'qwen3-tts-12hz-1.7b-customvoice-q8_0.gguf'
$binary=Get-ChildItem -LiteralPath (Join-Path $PSScriptRoot 'bin') -Recurse -Filter audiocpp_cli.exe -File | Select-Object -First 1
if(!$binary -or !(Test-Path -LiteralPath $model -PathType Leaf)){throw '本地推理程序或语音模型缺失。'}
$dest=New-Item -ItemType Directory -Path $OutDir -Force
$manifest=Join-Path $dest.FullName 'voice-manifest.json'
& $binary.FullName --task tts --family qwen3_tts --model $model --backend cpu --threads 4 --speaker Serena --language chinese --instruct $Instruct --batch-text-file $inputFile --out-dir $dest.FullName --batch-manifest-out $manifest
exit $LASTEXITCODE
