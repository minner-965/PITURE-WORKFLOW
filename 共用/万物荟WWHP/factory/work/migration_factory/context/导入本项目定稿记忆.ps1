[CmdletBinding()]
param([string]$CodexDirectory)
$ErrorActionPreference = 'Stop'
function Get-NoteDigest([string]$Path) {
    $sha = [Security.Cryptography.SHA256]::Create()
    $stream = [IO.File]::OpenRead($Path)
    try {
        return [BitConverter]::ToString($sha.ComputeHash($stream))
    } finally {
        $stream.Dispose()
        $sha.Dispose()
    }
}
if ([string]::IsNullOrWhiteSpace($CodexDirectory)) {
    $CodexDirectory = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $env:USERPROFILE '.codex' }
}
$source = Join-Path $PSScriptRoot '项目定稿.md'
if (-not (Test-Path -LiteralPath $source -PathType Leaf)) { throw "未找到项目定稿文件 $source" }
$folder = Join-Path $CodexDirectory 'memories_v2/extensions/ad_hoc/notes'
[IO.Directory]::CreateDirectory($folder) | Out-Null
$target = Join-Path $folder '2026-11-27-wanwuhui-factory-migration-approved.md'
if (Test-Path -LiteralPath $target) {
    if ((Get-NoteDigest $source) -eq (Get-NoteDigest $target)) {
        Write-Output "本项目定稿记忆已经就绪 $target"
        return
    }
    throw "目标同名记忆已有不同内容，请对照两份文件决定采用的版本。已有文件 $target"
}
[IO.File]::Copy($source, $target, $false)
if ((Get-NoteDigest $source) -ne (Get-NoteDigest $target)) { throw '记忆写入后校验失败' }
Write-Output "已导入本项目定稿记忆 $target"
