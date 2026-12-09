[CmdletBinding()]
param([string]$Destination)
$ErrorActionPreference = 'Stop'
$baseDir = [IO.Path]::GetFullPath($PSScriptRoot)
if (-not $Destination) { $Destination = Join-Path $baseDir 'WWH-restored' }
$target = [IO.Path]::GetFullPath($Destination).TrimEnd('\')
$parentDir = [IO.Path]::GetDirectoryName($target)
$leaf = [IO.Path]::GetFileName($target)
if (-not $parentDir -or -not $leaf) { throw '请指定新的子目录作为恢复位置。' }
if ([IO.Directory]::Exists($target) -or [IO.File]::Exists($target)) { throw "目标已存在，请指定一个新目录。 $target" }
$archiveList = @(Get-ChildItem -LiteralPath $baseDir -Filter '*.zip' -File | Where-Object { $_.Name -like '*Codex*' })
if ($archiveList.Count -ne 1) {throw '请把完整项目 ZIP、SHA256.txt 和恢复脚本放在同一目录。'}
$archive = $archiveList[0].FullName
$expected = ((Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $baseDir 'SHA256.txt')).Trim() -split '\s+')[0]
if ($expected -notmatch '^[a-fA-F0-9]{64}$') {throw 'SHA256.txt 内容不完整。'}
Write-Host '正在核对整包 SHA-256。大型压缩包可能需要几分钟。'
$readStream = [IO.File]::OpenRead($archive)
$algorithm = [System.Security.Cryptography.SHA256]::Create()
try { $actual = [BitConverter]::ToString($algorithm.ComputeHash($readStream)).Replace('-','') }
finally { $algorithm.Dispose(); $readStream.Dispose() }
if ($actual -ne $expected) {throw '压缩包校验失败，请核对传输后的文件。'}
[IO.Directory]::CreateDirectory($parentDir) | Out-Null
$partial = [IO.Path]::GetFullPath((Join-Path $parentDir ($leaf+'.partial')))
if ([IO.Path]::GetDirectoryName($partial) -ne $parentDir -or [IO.Path]::GetDirectoryName($target) -ne $parentDir) {throw '请指定有效的本地目录。'}
$tag = Join-Path $partial '.wwh-restore'
if (Test-Path -LiteralPath $partial) {
    if ((Get-Item -LiteralPath $partial).Attributes -band [IO.FileAttributes]::ReparsePoint) {throw '临时恢复目录是一个链接，请选新的恢复目录。'}
    if (-not (Test-Path -LiteralPath $tag) -or (Get-Content -Raw -LiteralPath $tag).Trim() -ne $expected) {throw '有同名目录，无法识别为此次恢复的进度。请指定新目录。'}
} else {
    [IO.Directory]::CreateDirectory($partial) | Out-Null
    [IO.File]::WriteAllText($tag, $expected)
}
$tar = (Get-Command tar.exe -ErrorAction Stop).Source
Write-Host '开始解压。中断后再次运行同一命令可以恢复至同一临时位置。'
& $tar -xf $archive -C $partial
if ($LASTEXITCODE -ne 0) {throw "解压失败，临时目录保留在 $partial"}
if (-not (Test-Path -LiteralPath (Join-Path $partial 'WWHP\wwh.cmd'))) {throw '解压结果缺少项目入口。'}
[IO.Directory]::Move($partial, $target)
$projectRoot = Join-Path $target 'WWHP'
Write-Host "项目已解压到 $projectRoot"
& (Join-Path $projectRoot 'wwh.cmd') init
if ($LASTEXITCODE -ne 0) {throw "初始化需要处理，项目已保留在 $projectRoot。参见《从这里开始.md》。"}
Write-Host "初始化通过。请在新电脑 Codex 中打开 $projectRoot"
