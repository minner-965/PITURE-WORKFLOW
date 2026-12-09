param([string]$Destination,[string]$Bundle)
$ErrorActionPreference='Stop'
if (!$Bundle) {
    if (Test-Path -LiteralPath (Join-Path $PSScriptRoot 'payload') -PathType Container) { $Bundle=$PSScriptRoot }
    else {
        $packages=@(Get-ChildItem -LiteralPath $PSScriptRoot -File -Filter '*Windows-x64.zip')
        if ($packages.Count -ne 1) { throw '请将恢复工具放在完整 ZIP 旁边，或者指定 -Bundle。' }
        $Bundle=$packages[0].FullName
    }
}
$Bundle=(Resolve-Path -LiteralPath $Bundle).Path
if (!$Destination) {
    if (Test-Path -LiteralPath 'D:\') { $Destination='D:\Wanwu\WechatVideo' }
    else { $Destination=Join-Path $env:USERPROFILE 'Documents\Wanwu\WechatVideo' }
}
$Destination=[IO.Path]::GetFullPath($Destination)
Add-Type -AssemblyName System.IO.Compression.FileSystem
function Get-ArchiveHash([string]$Path) {
    $file=[IO.File]::OpenRead($Path)
    $hash=[Security.Cryptography.SHA256]::Create()
    try { return ([BitConverter]::ToString($hash.ComputeHash($file))).Replace('-','').ToLowerInvariant() }
    finally { $hash.Dispose(); $file.Dispose() }
}
$outer=$null
$cache=Join-Path $Destination '_restore_cache'
$flag=Join-Path $cache 'WH-article-restore.id'
$done=Join-Path $Destination '_kit\restore.complete.json'
try {
    if (Test-Path -LiteralPath $Bundle -PathType Leaf) {
        $outer=[IO.Compression.ZipFile]::OpenRead($Bundle)
        $sr=New-Object IO.StreamReader($outer.GetEntry('bundle.json').Open())
        try { $spec=$sr.ReadToEnd() | ConvertFrom-Json } finally { $sr.Dispose() }
    } else { $spec=Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $Bundle 'bundle.json') | ConvertFrom-Json }
    if ($spec.project -ne 'wanwuhui-wechat-series' -or $spec.schema -ne 1) { throw '请选择万物荟公众号视频项目迁移包。' }
    if (Test-Path -LiteralPath $done) {
        $prior=Get-Content -Raw -Encoding UTF8 -LiteralPath $done | ConvertFrom-Json
        if ($prior.id -ne $spec.id) { throw '目标已有另一份项目，请选择新的空目录。' }
        Write-Output "项目已恢复。可在 Codex 中打开 $Destination"
        return
    }
    if (Test-Path -LiteralPath $Destination) {
        if (!(Test-Path -LiteralPath $flag) -and @(Get-ChildItem -LiteralPath $Destination -Force).Count -gt 0) { throw '目标目录已有其他文件。请传入一个新的项目目录。' }
        if ((Test-Path -LiteralPath $flag) -and (Get-Content -LiteralPath $flag -Raw).Trim() -ne $spec.id) { throw '当前目录正在恢复另一份项目。' }
    }
    [void][IO.Directory]::CreateDirectory($cache)
    [IO.File]::WriteAllText($flag,[string]$spec.id)
    function Copy-BundleMember([string]$Member,[string]$Target) {
        if ($outer) {
            $entry=$outer.GetEntry($Member)
            if (!$entry) {throw "缺少 $Member"}
            [IO.Compression.ZipFileExtensions]::ExtractToFile($entry,$Target,$true)
        } else { Copy-Item -LiteralPath (Join-Path $Bundle $Member) -Destination $Target -Force }
    }
    $runtime=$spec.parts | Where-Object file -eq '01-runtime.zip'
    $rt=Join-Path $cache $runtime.file
    if (!(Test-Path -LiteralPath $rt) -or (Get-ArchiveHash $rt) -ne $runtime.sha256) {
        Copy-BundleMember ('payload/'+$runtime.file) $rt
        if ((Get-ArchiveHash $rt) -ne $runtime.sha256) {throw '运行环境分包损坏，请重新复制。'}
    }
    $boot=Join-Path $cache 'bootstrap'
    $z=[IO.Compression.ZipFile]::OpenRead($rt)
    try {
        foreach ($item in $z.Entries) {
            if (!$item.FullName.StartsWith('_kit/runtime/python/')) {continue}
            $relative=$item.FullName.Substring('_kit/runtime/python/'.Length)
            if (!$relative -or $relative -match '^(Lib/(site-packages|test|idlelib|tkinter)/|Scripts/|include/|libs/|tcl/)') {continue}
            $out=[IO.Path]::GetFullPath((Join-Path $boot $relative))
            if (!$out.StartsWith(([IO.Path]::GetFullPath($boot)+'\'),[StringComparison]::OrdinalIgnoreCase)) {throw '无效的程序路径'}
            [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($out))
            [IO.Compression.ZipFileExtensions]::ExtractToFile($item,$out,$true)
        }
    } finally { $z.Dispose() }
    $unpack=Join-Path $cache 'unpack.py'
    Copy-BundleMember 'unpack.py' $unpack
    if ((Get-ArchiveHash $unpack) -ne $spec.unpackSha256) {throw '恢复程序文件不完整。'}
} finally {if ($outer) {$outer.Dispose()}}
$env:PYTHONUTF8='1'
& (Join-Path $boot 'python.exe') -I -X utf8 -B $unpack $Bundle $Destination
if ($LASTEXITCODE -ne 0) {throw '恢复尚未完成，请保留目录并按错误信息重试。'}
$actual=(Resolve-Path -LiteralPath $cache).Path
if ([IO.Path]::GetDirectoryName($actual) -eq (Resolve-Path -LiteralPath $Destination).Path -and [IO.Path]::GetFileName($actual) -eq '_restore_cache' -and (Get-Content -Raw -LiteralPath $flag).Trim() -eq $spec.id -and (Test-Path -LiteralPath $done)) {
    Remove-Item -LiteralPath $actual -Recurse -Force
}
