param([Parameter(Mandatory)][ValidatePattern('^[a-z]+-[0-9]{3}$')][string]$Episode,[int]$Port=3061,[switch]$Preview,[switch]$Resume,[switch]$FromComposition,[switch]$Remix)
$ErrorActionPreference='Stop'
$ep=Join-Path $PSScriptRoot $Episode
$work=(Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$shared=Join-Path (Split-Path $PSScriptRoot) 'chronicle'
. (Join-Path $PSScriptRoot '../../project-tools.ps1')
$python=$projectPython
$env:PYTHONPATH=(Resolve-Path (Join-Path $work 'revision-tools/pylib')).Path
$env:PYTHONUTF8='1'
$env:HF_STATIC_DEDUP='false'
$wrapper=Join-Path $work 'hyperframes-tools/hyperframes.ps1'
$film=Join-Path $ep 'film'
function Copy-MatrixFilm {
    $rules=Get-Content -Raw -Encoding utf8 -LiteralPath (Join-Path $PSScriptRoot '制作规则.json') | ConvertFrom-Json
    if (!$rules.矩阵交付.入口) { return }
    $bridge=Join-Path (Split-Path $work) $rules.矩阵交付.入口
    if (Test-Path -LiteralPath $bridge -PathType Leaf) {
        & $python -B -X utf8 $bridge article $Episode
        if ($LASTEXITCODE -ne 0) { throw '成片已保存，矩阵交付失败。可从「归集已有成片」重试。' }
    }
}
function PublicationStatus {
    $parts=$Episode.Split('-')
    $publisher=if($parts[0] -eq 'white'){'跨境白皮书'}else{'检验检疫与跨境电商'}
    $directory=Get-Content -Raw -Encoding utf8 -LiteralPath (Join-Path $PSScriptRoot '公众号制作队列.json') | ConvertFrom-Json -AsHashtable
    $row=$directory[$publisher]['文章'][([int]$parts[1])-1]
    if($row['状态'] -eq '初版已清理'){return '初版已清理'}
    if($row['状态'] -eq '付费跳过'){return '付费跳过'}
    if(!$row['内容原文']){return '待核原文'}
    return '可制作'
}
$sourceStatus=PublicationStatus
if($sourceStatus -ne '可制作'){Write-Output $sourceStatus;return}
$slot=$null
while(!$slot){
    try{$slot=[IO.File]::Open((Join-Path $PSScriptRoot 'render-slot.lock'),'OpenOrCreate','ReadWrite','None')}
    catch [IO.IOException]{Start-Sleep -Seconds 3}
}
try{
# Previously accepted legacy projects keep their own rendering and review receipts.
$newDirection = $true
if ($newDirection) {
    $entry = Join-Path (Split-Path $work) '_kit/science_workflow.py'
    if ($Preview) {
        & $python -B -X utf8 $entry $ep
    } else {
        & $python -B -X utf8 $entry $ep --series-delivery
    }
    if ($LASTEXITCODE -ne 0) { throw '逐篇画面或配乐验收未通过，请查看本集制片记录。' }
    if (!$Preview) {
        & $python (Join-Path $shared 'update-queue.py')
        if ($LASTEXITCODE -ne 0) { throw '已保存本篇验收记录，队列更新失败。' }
        Copy-MatrixFilm
    }
    return
}
$previousMotion='none'
$motion=$null
if(Test-Path -LiteralPath (Join-Path $ep 'verified.json')){
    $oldProof=Get-Content -Raw -Encoding utf8 -LiteralPath (Join-Path $ep 'verified.json') | ConvertFrom-Json
    if($oldProof.PSObject.Properties['motionCanvasFingerprint']){$previousMotion=$oldProof.motionCanvasFingerprint}
    $motionJson=& $python (Join-Path $PSScriptRoot 'motion_shots.py') $ep
    if($LASTEXITCODE -ne 0){throw 'Motion Canvas 镜头清单或素材无效。'}
    $motion=$motionJson | ConvertFrom-Json
}
if($Remix -and (!$motion -or $motion.fingerprint -ne $previousMotion)){throw '插入镜头有变化，需要完整画面渲染。'}
if($Remix){
    $prior=Get-Content -Raw -Encoding utf8 -LiteralPath (Join-Path $ep 'delivery.json') | ConvertFrom-Json
    $priorProof=Get-Content -Raw -Encoding utf8 -LiteralPath (Join-Path $ep 'verified.json') | ConvertFrom-Json
    $currentEdition=Get-Content -Raw -Encoding utf8 -LiteralPath (Join-Path $ep '风格断点.json') | ConvertFrom-Json
    if($priorProof.edition.name -ne $currentEdition.name -or (Get-Item -LiteralPath $prior.file).Length -ne $priorProof.size){throw '当前画面版本还未核验，需完整渲染。'}
    $oldScenes=(Get-Content -Raw -Encoding utf8 -LiteralPath (Join-Path $ep 'timing.json') | ConvertFrom-Json).scenes | ConvertTo-Json -Depth 12 -Compress
    $beforeLayout=(Get-FileHash -LiteralPath (Join-Path $film 'index.html')).Hash
}
if($Resume -and $motion -and $motion.fingerprint -eq $previousMotion -and !$Remix -and (Test-Path -LiteralPath (Join-Path $ep 'verified.json')) -and (Test-Path -LiteralPath (Join-Path $ep 'delivery.json'))){
    $proof=Get-Content -Raw -Encoding utf8 -LiteralPath (Join-Path $ep 'verified.json')|ConvertFrom-Json
    $prior=Get-Content -Raw -Encoding utf8 -LiteralPath (Join-Path $ep 'delivery.json')|ConvertFrom-Json
    $priorCaptions=[IO.Path]::ChangeExtension($prior.file,'.srt')
    $rule=Get-Content -Raw -Encoding utf8 -LiteralPath (Join-Path $PSScriptRoot '风格轮换.json')|ConvertFrom-Json
    $currentDesign=($null -eq $proof.edition) -or ($proof.edition.seriesNumber -lt $rule.逐篇生效序号) -or ($proof.edition.selection -eq '逐篇选型-v1' -and $proof.renderEngine -eq $proof.edition.engine -and $proof.PSObject.Properties['libraryShots'])
    $voiceStatus=& $python (Join-Path $PSScriptRoot 'voice_profile.py') $ep
    if($LASTEXITCODE -ne 0){throw '无法读取配音断点。'}
    $currentVoice=($voiceStatus -eq 'current')
    $copyStatus=& $python (Join-Path $PSScriptRoot 'brand_editor.py') $ep --current
    if($LASTEXITCODE -ne 0){throw '无法核对当前文案与验收记录。'}
    if($FromComposition -and !$currentVoice){throw '已更换配音，请根据新录音重建分镜与字幕。'}
    if($currentDesign -and $currentVoice -and $copyStatus -eq 'current' -and ($false -eq $proof.publicationDateLabels) -and (Test-Path -LiteralPath $prior.file) -and (Test-Path -LiteralPath $priorCaptions) -and (Get-Item -LiteralPath $prior.file).Length -eq $proof.size){
        & $python (Join-Path $PSScriptRoot 'brand_editor.py') $ep
        if($LASTEXITCODE -ne 0){throw '口播稿导出失败'}
        Copy-MatrixFilm
        return
    }
}
if(!$FromComposition){
& $python (Join-Path $shared 'finish-audio.py') $ep *> (Join-Path $ep 'build.log')
if($LASTEXITCODE -ne 0){throw "Speech, captions or composition failed in $ep/build.log"}
}
# Audit after actual still selection and moving-shot composition, before either renderer or handoff.
if (!$Preview) {
    & $python -B -X utf8 (Join-Path (Split-Path $work) '_kit/material_audit.py') reserve $ep
    if ($LASTEXITCODE -ne 0) { throw '素材复用验收未通过，请按错误提示调整镜头。' }
}
$delivery=Get-Content (Join-Path $ep 'delivery.json') -Raw -Encoding utf8|ConvertFrom-Json
$stage=Join-Path $ep 'encode'
[IO.Directory]::CreateDirectory($stage)|Out-Null
$pending=Join-Path $stage ([IO.Path]::GetFileName($delivery.file))
if($FromComposition){
    $releasedCaptions=[IO.Path]::ChangeExtension($delivery.file,'.srt')
    Copy-Item -LiteralPath $releasedCaptions -Destination ([IO.Path]::ChangeExtension($pending,'.srt')) -Force
}
# Validate before either renderer and keep the source film untouched.
$motionJson=& $python (Join-Path $PSScriptRoot 'motion_shots.py') $ep
if($LASTEXITCODE -ne 0){throw 'Motion Canvas 镜头清单或素材无效。'}
$motion=$motionJson | ConvertFrom-Json
$editionFile=Join-Path $ep '风格断点.json'
$engine=if(Test-Path -LiteralPath $editionFile){(Get-Content -Raw -Encoding utf8 -LiteralPath $editionFile|ConvertFrom-Json).engine}
if($Remix){
    $newScenes=(Get-Content -Raw -Encoding utf8 -LiteralPath (Join-Path $ep 'timing.json') | ConvertFrom-Json).scenes | ConvertTo-Json -Depth 12 -Compress
    if($newScenes -ne $oldScenes -or $beforeLayout -ne (Get-FileHash -LiteralPath (Join-Path $film 'index.html')).Hash){throw '镜头或字幕有变化，需要重新渲染画面。'}
    $ffmpeg=Join-Path $work 'hyperframes-tools/ffmpeg/bin/ffmpeg.exe'
    & $ffmpeg -hide_banner -loglevel error -nostdin -y -i $prior.file -i (Join-Path $film 'assets/mix.wav') -map 0:v:0 -c:v copy -map 1:a:0 -c:a aac -b:a 256k -movflags '+faststart' $pending
    if($engine -eq 'Remotion' -and $LASTEXITCODE -eq 0){
        $receiptFile=Join-Path $ep 'remotion-receipt.json'
        $receipt=Get-Content -Raw -Encoding utf8 -LiteralPath $receiptFile|ConvertFrom-Json
        $receipt.sha256=(Get-FileHash -Algorithm SHA256 -LiteralPath $pending).Hash.ToLowerInvariant()
        $receipt|ConvertTo-Json -Depth 10|Set-Content -Encoding utf8 -LiteralPath $receiptFile
    }
}elseif($engine -eq 'Remotion'){
    $renderer=Join-Path (Split-Path $PSScriptRoot) 'remotion-studio/render.cjs'
    $env:MOTION_PYTHON=$python
    & node $renderer $ep $pending *> (Join-Path $ep 'render.log')
}else{
if($motion.shots.Count -gt 0){
    & $python (Join-Path $PSScriptRoot 'motion_shots.py') $ep stage | Out-Null
    if($LASTEXITCODE -ne 0){throw 'Motion Canvas 画面准备失败。'}
    $film=Join-Path $stage 'motion-film'
}
& $wrapper check $film --json *> (Join-Path $ep 'check.log')
$rep=Get-ChildItem (Join-Path $film '.hyperframes/artifacts/checks') -File|Sort-Object LastWriteTime -Descending|Select-Object -First 1
if(!$rep){throw 'No HyperFrames check report'}
$report=Get-Content $rep.FullName -Encoding utf8 -Raw|ConvertFrom-Json
if(($report.PSObject.Properties.Value|ForEach-Object {$_.errorCount}|Measure-Object -Sum).Sum -gt 0){throw "Resolve HyperFrames check errors in $ep/check.log"}
if($Preview){
    $previewArgs=@('-NoProfile','-File',$wrapper,'preview',$film,'--port',$Port,'--foreground','--no-open')
    $null=Start-Process -FilePath (Get-Command pwsh).Source -ArgumentList $previewArgs -WindowStyle Hidden -RedirectStandardOutput (Join-Path $ep 'preview.log') -RedirectStandardError (Join-Path $ep 'preview-error.log') -PassThru
}
& $wrapper snapshot $film --review *> (Join-Path $ep 'review.log')
if($LASTEXITCODE -ne 0){throw "Review capture failed in $ep/review.log"}
& $wrapper render $film --quality delivery --sdr --workers 2 -o $pending *> (Join-Path $ep 'render.log')
}
if($LASTEXITCODE -ne 0){throw "Render failed in $ep/render.log"}
& $python (Join-Path $shared 'verify-film.py') $ep $pending $motion.fingerprint *> (Join-Path $ep 'verify.log')
if($LASTEXITCODE -ne 0){throw "Encoded file failed verification in $ep/verify.log"}
$pendingCaptions=[IO.Path]::ChangeExtension($pending,'.srt')
if(!(Test-Path -LiteralPath $pendingCaptions -PathType Leaf)){throw 'The timed subtitle file is missing.'}
$sourceStatus=PublicationStatus
if($sourceStatus -ne '可制作'){Write-Output $sourceStatus;return}
[IO.File]::Move($pendingCaptions,[IO.Path]::ChangeExtension($delivery.file,'.srt'),$true)
[IO.File]::Move($pending,$delivery.file,$true)
& $python (Join-Path $PSScriptRoot 'brand_editor.py') $ep
if($LASTEXITCODE -ne 0){throw '口播稿导出失败'}
if (!$Preview) {
    & $python -B -X utf8 (Join-Path (Split-Path $work) '_kit/material_audit.py') final $ep
    if ($LASTEXITCODE -ne 0) { throw '素材记录未能完成，暂停队列更新和交付。' }
}
& $python (Join-Path $shared 'update-queue.py')
if($LASTEXITCODE -ne 0){throw '成片已保存，目录更新待重试。'}
Copy-MatrixFilm
Get-Content (Join-Path $ep 'verify.log') -Tail 1
}finally{$slot.Dispose()}
