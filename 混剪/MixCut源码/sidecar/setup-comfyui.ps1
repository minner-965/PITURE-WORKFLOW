<#
Rebuilds the MixCut digital-human ComfyUI exactly as tested in stage 11 (progress log in docs/, stage 11).
Safe to run again: every step checks what is already there, keeps what matches, and stops
with a clear message instead of overwriting anything it did not create.

  powershell -ExecutionPolicy Bypass -File sidecar\setup-comfyui.ps1 [-Root D:\ComfyUI] [-ModelsRoot D:\ComfyUI_models]
      [-Portable7z <local ComfyUI_windows_portable_nvidia.7z>] [-SkipModels] [-HfEndpoint https://hf-mirror.com]

What it sets up (pins live in sidecar\comfyui\*.json / *.txt):
  1  ComfyUI v0.46.0 portable (nvidia, cu130), SHA-256 checked
  2  8 custom nodes at fixed commits (custom_nodes.json)
  3  local patch of ComfyUI-LatentSyncWrapper (patches\), applied only over the exact upstream file
  4  76 pinned Python packages on top of the portable build, --no-deps so torch stays as shipped
  5  ffmpeg.exe in <Root>\tools\ffmpeg (LatentSync calls ffmpeg from PATH)
  6  extra_model_paths.yaml pointing ComfyUI at the models folder
  7  model files (models.json, about 103 GB, resumable) unless -SkipModels
  8  node-loaded weights (node_assets.json): DWPose, BiRefNet, InsightFace buffalo_l
  9  two directory junctions LatentSync resolves its checkpoints through
 10  ~\.latentsync16_dependencies_installed so LatentSync never runs pip by itself
 11  run_mixcut.bat launcher, then an import / CUDA self-check
Script text is ASCII on purpose: Windows PowerShell 5.1 reads BOM-less files in the ANSI code page.
#>
[CmdletBinding()]
param(
    [string] $Root = 'D:\ComfyUI',
    [string] $ModelsRoot = 'D:\ComfyUI_models',
    [string] $Portable7z = '',
    [switch] $SkipModels,
    [string] $HfEndpoint = ''
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
# The Python helpers print UTF-8 (model names and progress in Chinese); decode them as UTF-8.
[Console]::OutputEncoding = New-Object Text.UTF8Encoding($false)
$Here = Join-Path $PSScriptRoot 'comfyui'
$Spec = Get-Content -LiteralPath (Join-Path $Here 'custom_nodes.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$Steps = 11
$script:Step = 0

function Step([string] $Title) { $script:Step++; Write-Host ("[{0}/{1}] {2}" -f $script:Step, $Steps, $Title) -ForegroundColor Cyan }
function Info([string] $Text) { Write-Host "    $Text" }
function Fail([string] $Text) { throw $Text }

function Get-Sha256([string] $File) { (Get-FileHash -LiteralPath $File -Algorithm SHA256).Hash.ToLowerInvariant() }

function Get-BlobId([byte[]] $Body) {
    $head = [Text.Encoding]::ASCII.GetBytes("blob $($Body.Length)`0")
    $sha = [Security.Cryptography.SHA1]::Create()
    try { return ([BitConverter]::ToString($sha.ComputeHash([byte[]]($head + $Body))) -replace '-', '').ToLowerInvariant() }
    finally { $sha.Dispose() }
}

# git blob ids of a file as-is and with CRLF folded to LF. Upstream may store CRLF in the blob itself
# (LatentSyncWrapper's nodes.py does), while a checkout with core.autocrlf=true adds CRLF to an LF blob;
# matching either form covers both.
function Get-GitBlobIds([string] $File) {
    $bytes = [IO.File]::ReadAllBytes($File)
    $ms = New-Object IO.MemoryStream
    for ($i = 0; $i -lt $bytes.Length; $i++) {
        if ($bytes[$i] -eq 13 -and $i + 1 -lt $bytes.Length -and $bytes[$i + 1] -eq 10) { continue }
        $ms.WriteByte($bytes[$i])
    }
    return @((Get-BlobId $bytes), (Get-BlobId $ms.ToArray()))
}

function Save-Url([string] $Url, [string] $Dest) {
    Info "downloading $Url"
    $tmp = "$Dest.part"
    & curl.exe -L --fail --retry 5 --retry-delay 5 -C - -o $tmp $Url
    if ($LASTEXITCODE -ne 0) { Fail "Download failed ($LASTEXITCODE): $Url" }
    Move-Item -LiteralPath $tmp -Destination $Dest -Force
}

function Assert-Hash([string] $File, [string] $Expected) {
    $got = Get-Sha256 $File
    if ($got -ne $Expected.ToLowerInvariant()) {
        Move-Item -LiteralPath $File -Destination "$File.bad" -Force
        Fail "Checksum mismatch for $File (got $got, expected $Expected). Moved aside to .bad."
    }
}

function Invoke-Py {
    & $script:Py @args
    if ($LASTEXITCODE -ne 0) { Fail "Python step failed ($LASTEXITCODE): $($args -join ' ')" }
}

$Downloads = Join-Path (Split-Path -Parent $Root) ((Split-Path -Leaf $Root) + '_downloads')
New-Item -ItemType Directory -Force -Path $Downloads | Out-Null
if ($HfEndpoint) { $env:HF_ENDPOINT = $HfEndpoint }

# 1 ---------------------------------------------------------------------------------------
Step "ComfyUI $($Spec.comfyui.version) portable in $Root"
$VersionFile = Join-Path $Root 'ComfyUI\comfyui_version.py'
if (Test-Path -LiteralPath $VersionFile) {
    $want = $Spec.comfyui.version.TrimStart('v')
    if ((Get-Content -LiteralPath $VersionFile -Raw) -notmatch [regex]::Escape("""$want""")) {
        Fail "$Root already holds a different ComfyUI version (see $VersionFile). Use another -Root or move it away."
    }
    Info 'already installed'
} else {
    if ((Test-Path -LiteralPath $Root) -and (Get-ChildItem -LiteralPath $Root -Force | Select-Object -First 1)) {
        Fail "$Root exists, is not empty and has no ComfyUI in it. Use another -Root."
    }
    $archive = $Portable7z
    if (!$archive) {
        $archive = Join-Path $Downloads 'ComfyUI_windows_portable_nvidia.7z'
        if (!(Test-Path -LiteralPath $archive)) { Save-Url $Spec.comfyui.portable_url $archive }
    }
    Info 'verifying archive (SHA-256)'
    if ((Get-Sha256 $archive) -ne $Spec.comfyui.portable_sha256) { Fail "Archive checksum mismatch: $archive" }
    $sevenZip = Join-Path $Downloads '7zr.exe'
    if (!(Test-Path -LiteralPath $sevenZip)) { Save-Url 'https://github.com/ip7z/7zip/releases/download/26.04/7zr.exe' $sevenZip }
    Assert-Hash $sevenZip '256feca8e274e5da655e2a284fabafd9f554365eb164862089dacd4e8276d282'
    $stage = Join-Path $Downloads 'extract'
    if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force }
    Info 'extracting (about 2 GB)'
    & $sevenZip x $archive "-o$stage" -y | Out-Null
    if ($LASTEXITCODE -ne 0) { Fail "Extraction failed ($LASTEXITCODE)" }
    New-Item -ItemType Directory -Force -Path $Root | Out-Null
    Get-ChildItem -LiteralPath (Join-Path $stage 'ComfyUI_windows_portable') -Force | Move-Item -Destination $Root
    Remove-Item -LiteralPath $stage -Recurse -Force
}
$script:Py = Join-Path $Root 'python_embeded\python.exe'
$Comfy = Join-Path $Root 'ComfyUI'
$Nodes = Join-Path $Comfy 'custom_nodes'

# 2 ---------------------------------------------------------------------------------------
Step 'Custom nodes at pinned commits'
foreach ($n in $Spec.nodes) {
    $dir = Join-Path $Nodes $n.dir
    $marker = Join-Path $dir '.mixcut_commit'
    if (Test-Path -LiteralPath $dir) {
        $have = ''
        if (Test-Path -LiteralPath (Join-Path $dir '.git')) { $have = (& git -C $dir rev-parse HEAD 2>$null) }
        elseif (Test-Path -LiteralPath $marker) { $have = (Get-Content -LiteralPath $marker -Raw).Trim() }
        if ($have -ne $n.commit) { Fail "$($n.dir) is at '$have', expected $($n.commit). Move the folder away and run again." }
        Info "$($n.dir) ok"
        continue
    }
    $zip = Join-Path $Downloads "$($n.dir)-$($n.commit).zip"
    if (!(Test-Path -LiteralPath $zip)) { Save-Url "https://codeload.github.com/$($n.repo)/zip/$($n.commit)" $zip }
    $stage = Join-Path $Downloads "node-$($n.dir)"
    if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force }
    Expand-Archive -LiteralPath $zip -DestinationPath $stage
    $inner = Get-ChildItem -LiteralPath $stage -Directory | Select-Object -First 1
    Move-Item -LiteralPath $inner.FullName -Destination $dir
    Remove-Item -LiteralPath $stage -Recurse -Force
    Set-Content -LiteralPath $marker -Value $n.commit -Encoding ASCII
    Info "$($n.dir) installed ($($n.license))"
}

# 3 ---------------------------------------------------------------------------------------
Step 'Local patches'
foreach ($n in ($Spec.nodes | Where-Object { $_.patch })) {
    foreach ($p in $n.patch) {
        $target = Join-Path (Join-Path $Nodes $n.dir) $p.file
        $patched = Join-Path (Join-Path (Join-Path $Here 'patches') $n.dir) $p.file
        if ((Get-Sha256 $target) -eq (Get-Sha256 $patched)) { Info "$($n.dir)/$($p.file) already patched"; continue }
        if ((Get-GitBlobIds $target) -notcontains $p.base_blob) {
            Fail "$($n.dir)/$($p.file) differs from both upstream $($p.base_blob) and the MixCut patch. Not overwriting."
        }
        Copy-Item -LiteralPath $patched -Destination $target -Force
        Info "$($n.dir)/$($p.file) patched: $($p.why)"
    }
}

# 4 ---------------------------------------------------------------------------------------
Step 'Pinned Python packages (no dependency resolution, torch untouched)'
$torchBefore = (& $script:Py -s -c "import torch; print(torch.__version__)")
Invoke-Py -s -m pip install --disable-pip-version-check --no-warn-script-location --no-deps -q -r (Join-Path $Here 'requirements.lock.txt')
$torchAfter = (& $script:Py -s -c "import torch; print(torch.__version__)")
if ($torchBefore -ne $torchAfter) { Fail "torch changed from $torchBefore to $torchAfter; check requirements.lock.txt" }
Info "torch $torchAfter unchanged"
$check = (& $script:Py -s -m pip check 2>&1) | Out-String
Info ('pip check: ' + $check.Trim())

# 5 ---------------------------------------------------------------------------------------
Step 'ffmpeg on the launcher PATH'
$ffSrc = Get-ChildItem -LiteralPath (Join-Path $Root 'python_embeded\Lib\site-packages\imageio_ffmpeg\binaries') -Filter 'ffmpeg-*.exe' | Select-Object -First 1
if (!$ffSrc) { Fail 'imageio-ffmpeg binary not found; step 4 did not complete' }
$ffDir = Join-Path $Root 'tools\ffmpeg'
$ffDst = Join-Path $ffDir 'ffmpeg.exe'
New-Item -ItemType Directory -Force -Path $ffDir | Out-Null
if (!(Test-Path -LiteralPath $ffDst) -or (Get-Sha256 $ffDst) -ne (Get-Sha256 $ffSrc.FullName)) {
    Copy-Item -LiteralPath $ffSrc.FullName -Destination $ffDst -Force
    Info "copied $($ffSrc.Name)"
} else { Info 'already in place' }

# 6 ---------------------------------------------------------------------------------------
Step "Model paths -> $ModelsRoot"
$yaml = @"
# MixCut digital-human models live outside the ComfyUI folder so a ComfyUI reinstall keeps them.
# File list: sidecar/comfyui/models.json in the MixCut repository. Written by setup-comfyui.ps1.
mixcut_digital_human:
    base_path: $($ModelsRoot.Replace('\', '/'))
    is_default: true
    diffusion_models: |
        diffusion_models
        unet
    unet: unet
    text_encoders: text_encoders
    clip: text_encoders
    vae: vae
    clip_vision: clip_vision
    loras: loras
    wav2vec2: wav2vec2
    audio_encoders: |
        audio_encoders
        wav2vec2
    model_patches: model_patches
"@
$yamlPath = Join-Path $Comfy 'extra_model_paths.yaml'
$current = if (Test-Path -LiteralPath $yamlPath) { (Get-Content -LiteralPath $yamlPath -Raw -Encoding UTF8) -replace "`r`n", "`n" } else { '' }
if ($current.Trim() -ne ($yaml -replace "`r`n", "`n").Trim()) {
    if ($current) { Copy-Item -LiteralPath $yamlPath -Destination "$yamlPath.bak" -Force; Info 'previous file kept as extra_model_paths.yaml.bak' }
    [IO.File]::WriteAllText($yamlPath, ($yaml -replace "`r`n", "`n") + "`n", (New-Object Text.UTF8Encoding($false)))
    Info 'written'
} else { Info 'already up to date' }

# 7 ---------------------------------------------------------------------------------------
Step 'Model files (models.json)'
New-Item -ItemType Directory -Force -Path $ModelsRoot | Out-Null
if ($SkipModels) { Info 'skipped (-SkipModels)' }
else { Invoke-Py -I (Join-Path $Here 'download_models.py') $ModelsRoot }

# 8 ---------------------------------------------------------------------------------------
Step 'Weights that nodes load themselves (node_assets.json)'
Invoke-Py -I (Join-Path $Here 'fetch_node_assets.py') $Comfy $ModelsRoot

# 9 ---------------------------------------------------------------------------------------
Step 'LatentSync checkpoint junctions'
$lsTarget = Join-Path $ModelsRoot 'latentsync'
New-Item -ItemType Directory -Force -Path $lsTarget | Out-Null
# The node reads checkpoints/ next to its code and, for some files, relative to the process cwd (= $Root).
foreach ($link in @((Join-Path (Join-Path $Nodes 'ComfyUI-LatentSyncWrapper') 'checkpoints'), (Join-Path $Root 'checkpoints'))) {
    if (Test-Path -LiteralPath $link) {
        $item = Get-Item -LiteralPath $link -Force
        if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
            $to = @($item.Target)[0]
            if ([IO.Path]::GetFullPath($to).TrimEnd('\') -ieq [IO.Path]::GetFullPath($lsTarget).TrimEnd('\')) { Info "$link ok"; continue }
            Fail "$link points to $to, expected $lsTarget"
        }
        $content = @(Get-ChildItem -LiteralPath $link -Force -Recurse -File | Where-Object { $_.Name -ne 'put checkpoints here' })
        if ($content.Count -gt 0) { Fail "$link is a real folder with files in it; move them to $lsTarget first" }
        Remove-Item -LiteralPath $link -Recurse -Force
    }
    New-Item -ItemType Junction -Path $link -Target $lsTarget | Out-Null
    Info "$link -> $lsTarget"
}

# 10 --------------------------------------------------------------------------------------
Step 'Stop LatentSync from running pip on first use'
$flag = Join-Path $HOME '.latentsync16_dependencies_installed'
if (!(Test-Path -LiteralPath $flag)) { New-Item -ItemType File -Path $flag | Out-Null; Info "created $flag" } else { Info 'already set' }

# 11 --------------------------------------------------------------------------------------
Step 'Launcher and self-check'
Copy-Item -LiteralPath (Join-Path $Here 'run_mixcut.bat') -Destination (Join-Path $Root 'run_mixcut.bat') -Force
$probe = @'
import importlib, torch
mods = ["sageattention", "triton", "insightface", "onnxruntime", "diffusers", "pytorch_lightning", "soundfile", "imageio", "av", "gguf", "decord", "mediapipe"]
bad = []
for m in mods:
    try: importlib.import_module(m)
    except Exception as e: bad.append(f"{m}: {e}")
print("torch", torch.__version__, "cuda", torch.cuda.is_available(), torch.cuda.get_device_name(0) if torch.cuda.is_available() else "-")
import onnxruntime; print("onnxruntime providers", onnxruntime.get_available_providers())
if bad: raise SystemExit("import failures: " + "; ".join(bad))
print("imports ok")
'@
$probeFile = Join-Path $Downloads 'selfcheck.py'
[IO.File]::WriteAllText($probeFile, $probe)
Invoke-Py -s $probeFile
Write-Host ''
Write-Host "Done. Start ComfyUI with $Root\run_mixcut.bat (127.0.0.1:8188), then check every template:" -ForegroundColor Green
Write-Host "  $script:Py -I tools\gpu-bench\preflight.py <rendered workflow.json ...>"
Write-Host 'Reminder: InsightFace buffalo_l is licensed for non-commercial research only; replace or license it before commercial release.' -ForegroundColor Yellow
