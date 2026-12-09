[CmdletBinding()]
param([string] $Root)
$ErrorActionPreference = 'Stop'
if ([string]::IsNullOrWhiteSpace($Root)) {
    $dataRoot = $env:MIXCUT_DATA_ROOT
    if ([string]::IsNullOrWhiteSpace($dataRoot)) {
        $fixedRoot = 'F:\codex\WHFactory\runtime\mixcut-store'
        $dataRoot = if (Test-Path -LiteralPath $fixedRoot -PathType Container) { $fixedRoot } else { Join-Path $env:APPDATA 'MixCut' }
    }
    $Root = Join-Path $dataRoot 'sidecar'
}
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$OutputEncoding = [Console]::OutputEncoding

function Log([string] $Message) { [Console]::Error.WriteLine($Message) }
function Send-Result($Result) { [Console]::WriteLine(($Result | ConvertTo-Json -Depth 6 -Compress)) }

function Get-Sha256([string] $File) {
    $stream = [IO.File]::OpenRead($File)
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-', '') }
    finally { $sha.Dispose(); $stream.Dispose() }
}

function Test-Release([string] $Folder) {
    $exe = Join-Path $Folder 'venv\Scripts\python.exe'
    $entry = Join-Path $Folder 'mixcut_sidecar.py'
    if (!(Test-Path -LiteralPath $exe -PathType Leaf) -or !(Test-Path -LiteralPath $entry -PathType Leaf)) { return }
    $raw = & $exe -I -B $entry env-check
    if ($LASTEXITCODE -eq 0 -and $raw) {
        $answer = $raw | ConvertFrom-Json
        if ($answer.ok -and $answer.data.python.ok -and $answer.data.sau.ok -and $answer.data.chromium.ok) { return $answer }
    }
}

function Remove-OwnRelease([string] $Folder, [string] $Parent) {
    if (!(Test-Path -LiteralPath $Folder -PathType Container)) { return }
    $item = Get-Item -LiteralPath $Folder -Force
    if ($item.Parent.FullName -ne $Parent -or $item.Name -cnotmatch '^[0-9a-f]{16}$' -or
        ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Invalid release cleanup path' }
    Remove-Item -LiteralPath $item.FullName -Recurse -Force
}

function Install-Component {
    $bundle = Join-Path $PSScriptRoot 'dist\runtime.zip'
    $hashFile = Join-Path $PSScriptRoot 'dist\runtime.sha256'
    if (!(Test-Path -LiteralPath $bundle -PathType Leaf) -or !(Test-Path -LiteralPath $hashFile -PathType Leaf)) {
        throw 'Offline component package missing: sidecar\dist\runtime.zip or runtime.sha256'
    }
    $expected = ([IO.File]::ReadAllText($hashFile)).Trim().ToLowerInvariant()
    if ($expected -cnotmatch '^[0-9a-f]{64}$') { throw 'Invalid package checksum file' }
    $scripts = @('mixcut_sidecar.py', 'publishing.py', 'publish_events.py', 'publish_receipt.py', 'apply_patches.py', 'sau_conf.py', 'douyin_profile.py')
    $hashes = foreach ($name in (@('setup.ps1') + $scripts)) {
        Get-Sha256 (Join-Path $PSScriptRoot $name)
    }
    $signature = (@($expected) + $hashes) -join '-'
    $pointer = Join-Path $Root 'current.txt'
    $previous = ''
    if ([IO.File]::Exists($pointer)) { $previous = [IO.File]::ReadAllText($pointer).Trim() }
    if ($previous -cmatch '^[0-9a-f]{16}$') {
        $active = Join-Path $releases $previous
        $marker = Join-Path $active 'signature'
        if ([IO.File]::Exists($marker) -and [IO.File]::ReadAllText($marker) -ceq $signature) {
            Log 'Checking installed components...'
            try { $report = Test-Release $active } catch { Log 'The installed release requires repair.' }
            if ($null -ne $report -and $report.ok) {
                Log 'Installed components are ready.'
                return $report
            }
        }
    }

    Log 'Verifying offline package (SHA-256)...'
    if ((Get-Sha256 $bundle).ToLowerInvariant() -cne $expected) {
        throw 'Offline package checksum mismatch. Restore runtime.zip from the MixCut distribution.'
    }
    $id = [guid]::NewGuid().ToString('N').Substring(0,16)
    $new = Join-Path $releases $id
    $tempPointer = Join-Path $Root ('current-' + $id + '.tmp')
    $activated = $false
    try {
        Log 'Extracting Python, social-auto-upload and Chromium...'
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        [IO.Compression.ZipFile]::ExtractToDirectory($bundle, $new)
        foreach ($name in $scripts) { Copy-Item -LiteralPath (Join-Path $PSScriptRoot $name) -Destination $new }
        $env:MIXCUT_SIDECAR_STATE = Join-Path $Root 'state'
        Log 'Creating private Python 3.12 environment...'
        & (Join-Path $new 'python\python.exe') -I -B -m venv --without-pip (Join-Path $new 'venv')
        if ($LASTEXITCODE -ne 0) { throw 'Private venv creation failed' }
        & (Join-Path $new 'venv\Scripts\python.exe') -I -B (Join-Path $new 'apply_patches.py')
        if ($LASTEXITCODE -ne 0) { throw 'Upstream configuration failed' }
        Log 'Checking upstream modules and starting a local Chromium page...'
        $report = Test-Release $new
        if ($null -eq $report -or !$report.ok) { throw 'New release failed its environment check. See the component log.' }
        [IO.File]::WriteAllText((Join-Path $new 'signature'), $signature)
        [IO.File]::WriteAllText($tempPointer, $id)
        if ([IO.File]::Exists($pointer)) { [IO.File]::Replace($tempPointer, $pointer, [System.Management.Automation.Language.NullString]::Value) }
        else { [IO.File]::Move($tempPointer, $pointer) }
        $activated = $true
        Log 'Publishing components are ready.'
        # A packaged process may see a merged LocalAppData listing. Clean only the
        # physical store that received this installation, keeping its predecessor.
        try {
            $locate = 'import json, sys; from pathlib import Path; print(json.dumps(str(Path(sys.argv[1]).resolve(strict=True).parent)))'
            $rawPath = & (Join-Path $new 'venv\Scripts\python.exe') -I -B -c $locate (Join-Path $new 'mixcut_sidecar.py')
            if ($LASTEXITCODE -ne 0) { throw 'Cannot resolve this installation' }
            $physicalPath = $rawPath | ConvertFrom-Json
            if (![IO.Path]::IsPathRooted($physicalPath)) { throw 'Invalid installation location' }
            $activeRelease = Get-Item -LiteralPath $physicalPath -Force
            if ($activeRelease.Name -cne $id -or $activeRelease.Parent.Name -ne 'releases') { throw 'Invalid release parent' }
            $owned = $activeRelease.Parent.FullName
            foreach ($dir in (Get-ChildItem -LiteralPath $owned -Directory)) {
                if ($dir.Name -cmatch '^[0-9a-f]{16}$' -and $dir.Name -ne $id -and $dir.Name -ne $previous) {
                    try { Remove-OwnRelease $dir.FullName $owned }
                    catch { Log 'An unused release will be checked on the next repair.' }
                }
            }
        } catch { Log 'Unused releases will be checked on the next repair.' }
        return $report
    }
    finally {
        if (!$activated) { Remove-OwnRelease $new $releases }
        if ([IO.File]::Exists($tempPointer)) { [IO.File]::Delete($tempPointer) }
    }
}

$lock = $null
$exitCode = 0
try {
    $Root = [IO.Path]::GetFullPath($Root)
    $releases = [IO.Directory]::CreateDirectory((Join-Path $Root 'releases')).FullName
    try { $lock = [IO.File]::Open((Join-Path $Root 'install.lock'), 'OpenOrCreate', 'ReadWrite', 'None') }
    catch [IO.IOException] {
        if (($_.Exception.HResult -band 65535) -notin @(32,33)) { throw }
        Send-Result @{ok=$false; data=@{}; error='Another component installation is running.'}
        exit 1
    }
    $report = Install-Component
    Send-Result $report
}
catch {
    Log $_.Exception.Message
    Send-Result @{ok=$false; data=@{}; error=$_.Exception.Message}
    $exitCode = 2
}
finally {
    if ($null -ne $lock) { $lock.Dispose() }
}
exit $exitCode
