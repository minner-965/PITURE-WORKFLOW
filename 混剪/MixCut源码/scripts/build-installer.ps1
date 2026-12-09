# Build a self-contained installer in a fresh, short, fresh staging directory.
# Optional: -DotnetPath, -IsccPath, -ModelDir. No installed user data is read or overwritten.
param([string]$DotnetPath, [string]$IsccPath, [string]$ModelDir)
$ErrorActionPreference = 'Stop'
$RepoRoot = Split-Path -Parent $PSScriptRoot
function Resolve-Tool([string]$Explicit, [string]$Command, [string[]]$Candidates) {
    if ($Explicit) { if (!(Test-Path -LiteralPath $Explicit -PathType Leaf)) { throw "Tool not found: $Explicit" }; return (Resolve-Path -LiteralPath $Explicit).Path }
    $found = Get-Command $Command -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($found) { return $found.Source }
    foreach ($candidate in $Candidates) { if ($candidate -and (Test-Path -LiteralPath $candidate -PathType Leaf)) { return (Resolve-Path -LiteralPath $candidate).Path } }
    throw "Cannot find $Command. Supply its path explicitly."
}
$Dotnet = Resolve-Tool $DotnetPath 'dotnet.exe' @((Join-Path (Split-Path $RepoRoot -Parent) 'sdk\dotnet.exe'), (Join-Path $env:ProgramFiles 'dotnet\dotnet.exe'))
$Iscc = Resolve-Tool $IsccPath 'ISCC.exe' @((Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe'), (Join-Path $env:ProgramFiles 'Inno Setup 6\ISCC.exe'), (Join-Path $env:LOCALAPPDATA 'Programs\Inno Setup 6\ISCC.exe'))
if (!$ModelDir) { $ModelDir = Join-Path $RepoRoot 'publish\bin' }
$stageRoot = Join-Path ([IO.Path]::GetPathRoot($RepoRoot)) 'mcs'
$stage = Join-Path $stageRoot ([guid]::NewGuid().ToString('N').Substring(0, 8))
$cliStage = Join-Path $stage '_cli-build'
$payload = Join-Path $stage 'payload'
New-Item -ItemType Directory -Path $payload,$cliStage | Out-Null
Write-Host "Staging: $stage"
& $Dotnet publish (Join-Path $RepoRoot 'src\MixCut\MixCut.csproj') -c Release -r win-x64 --self-contained true -p:PublishSingleFile=false -p:PublishReadyToRun=true -p:IncludeNativeLibrariesForSelfExtract=true -o $payload -nologo
if ($LASTEXITCODE -ne 0) { throw 'WPF publish failed' }
& $Dotnet publish (Join-Path $RepoRoot 'src\MixCut.CliBridge\MixCut.CliBridge.csproj') -c Release -r win-x64 --self-contained true -p:PublishSingleFile=false -o $cliStage -nologo
if ($LASTEXITCODE -ne 0) { throw 'CLI publish failed' }
foreach ($name in @('MixCut.CliBridge.exe','MixCut.CliBridge.dll','MixCut.CliBridge.deps.json','MixCut.CliBridge.runtimeconfig.json')) { Copy-Item -LiteralPath (Join-Path $cliStage $name) -Destination $payload }
$bin = Join-Path $payload 'bin'
foreach ($name in @('ggml-large-v3-turbo.bin','ggml-htdemucs-4s.bin')) {
    $src = Join-Path $ModelDir $name
    if (!(Test-Path -LiteralPath $src -PathType Leaf)) { throw "Required model missing: $src" }
    Copy-Item -LiteralPath $src -Destination $bin
}
foreach ($name in @('ffmpeg.exe','ffprobe.exe','whisper-cli.exe','whisper.dll','ggml.dll','ggml-base.dll','ggml-cpu.dll')) {
    if (!(Test-Path -LiteralPath (Join-Path $bin $name) -PathType Leaf)) { throw "Required binary missing: $name" }
}
& python (Join-Path $PSScriptRoot "prune-runtime.py") (Join-Path $payload "sidecar\dist\runtime.zip")
if ($LASTEXITCODE -ne 0) { throw "Runtime archive sanitization failed" }
# Ship the CLI adapter and its pinned Click dependency, without tests or caches.
$harnessSource = Join-Path $RepoRoot 'agent-harness\cli_anything'
$harnessTarget = Join-Path $payload 'agent-harness\cli_anything'
Get-ChildItem -LiteralPath $harnessSource -File -Recurse | Where-Object { $_.Extension -eq '.py' -and $_.FullName -notmatch '(?i)\\(tests|__pycache__)\\' } | ForEach-Object {
    $relative = $_.FullName.Substring($harnessSource.Length + 1)
    $dest = Join-Path $harnessTarget $relative
    New-Item -ItemType Directory -Force -Path (Split-Path $dest -Parent) | Out-Null
    Copy-Item -LiteralPath $_.FullName -Destination $dest
}
New-Item -ItemType Directory -Force -Path (Join-Path $payload 'agent-harness\click') | Out-Null
Get-ChildItem -LiteralPath (Join-Path $PSScriptRoot 'vendor\click') -File | Copy-Item -Destination (Join-Path $payload 'agent-harness\click')
Copy-Item -LiteralPath (Join-Path $RepoRoot 'installer\cli-anything-mixcut.cmd'),(Join-Path $RepoRoot 'installer\cli-anything-mixcut.ps1') -Destination $payload
# Fail closed on accidental user data, private configuration, caches, test files and AnimateSwap.
$bad = Get-ChildItem -LiteralPath $payload -File -Recurse | Where-Object {
    $rel = $_.FullName.Substring($payload.Length + 1)
    $vendorSource = $rel -match '(?i)^Resources\\Brand\\vendor\\feishu-python\\' -and $_.Extension -eq '.py'
    ($rel -match '(?i)(^|\\)(__pycache__|tests?|qa|animateswap)(\\|$)') -or
    (!$vendorSource -and ($rel -match '(?i)(^|\\)(cache|logs?|accounts?|sessions?)(\\|$)' -or
    $_.Name -match '(?i)(\.pyc$|\.(db|sqlite|sqlite3|log)$|(^|[._-])(secret|credentials?|cookies?|session)([._-]|$)|^test[_-]|[_-]test\.)'))
}
if ($bad) { $bad | ForEach-Object { Write-Error -ErrorAction Continue "Unsafe payload path: $($_.FullName)" }; throw 'Payload safety check failed.' }
$auditFiles = @('MixCut.dll', 'MixCut.CliBridge.exe', 'MixCut.CliBridge.dll') | ForEach-Object { Get-Item -LiteralPath (Join-Path $payload $_) }
$auditFiles += Get-ChildItem -LiteralPath (Join-Path $payload 'Resources\Brand'),(Join-Path $payload 'agent-harness') -File -Recurse
$auditFiles += Get-Item -LiteralPath (Join-Path $payload 'cli-anything-mixcut.cmd'),(Join-Path $payload 'cli-anything-mixcut.ps1')
$audit = @($auditFiles | Sort-Object FullName | ForEach-Object { @{ path = $_.FullName.Substring($payload.Length + 1); sha256 = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant() } })
@{ version = '0.15.4'; files = $audit } | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $RepoRoot 'installer\out\MixCut-0.15.4-payload-sha256.json') -Encoding UTF8
$iss = Join-Path $RepoRoot 'installer\MixCut.iss'
& $Iscc "/DStageDir=$payload" $iss
if ($LASTEXITCODE -ne 0) { throw 'Inno Setup compilation failed' }
Write-Host "Build complete. Inspect installer/out and payload: $payload"
