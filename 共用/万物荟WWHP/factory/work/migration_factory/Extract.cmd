@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
set "FACTORY_ZIP=%~dp0WanWuHui-Factory-20261127.zip"
if not exist "%FACTORY_ZIP%" (
  echo 请将本文件与 WanWuHui-Factory-20261127.zip 放在同一目录。
  exit /b 2
)
set "FACTORY_TARGET=%~1"
if not defined FACTORY_TARGET set /p "FACTORY_TARGET=请输入新的空目录，例如 D:\WHFactory；直接回车将解包到旁边的 WHFactory 文件夹： "
if not defined FACTORY_TARGET set "FACTORY_TARGET=%~dp0WHFactory"
set "FACTORY_TARGET=%FACTORY_TARGET:"=%"
powershell.exe -NoLogo -NoProfile -Command "$ErrorActionPreference='Stop'; Add-Type -AssemblyName System.IO.Compression.FileSystem; $base=[IO.Path]::GetTempPath(); $temp=Join-Path $base ('WHFactory-'+[Guid]::NewGuid().ToString('N')); [void][IO.Directory]::CreateDirectory($temp); try { $zip=[IO.Compression.ZipFile]::OpenRead($env:FACTORY_ZIP); try { foreach ($item in @('unpack-runtime.zip','restore.py')) { $entry=$zip.GetEntry('tools/'+$item); if (-not $entry) { throw ('Missing '+$item) }; [IO.Compression.ZipFileExtensions]::ExtractToFile($entry,(Join-Path $temp $item),$false) } } finally { $zip.Dispose() }; [IO.Compression.ZipFile]::ExtractToDirectory((Join-Path $temp 'unpack-runtime.zip'),(Join-Path $temp 'python')); & (Join-Path $temp 'python/python.exe') -I -X utf8 -u (Join-Path $temp 'restore.py') $env:FACTORY_ZIP $env:FACTORY_TARGET; $rc=$LASTEXITCODE } finally { $full=[IO.Path]::GetFullPath($temp); if (([IO.Path]::GetDirectoryName($full) -eq $base.TrimEnd('\')) -and ([IO.Path]::GetFileName($full) -match '^WHFactory-[a-f0-9]{32}$')) { Remove-Item -LiteralPath $full -Recurse -Force } }; exit $rc"
set "result=%ERRORLEVEL%"
if "%result%"=="0" echo 解包和逐文件校验完成。请打开目标目录，双击“00-首次配置.cmd”。
if "%~1"=="" pause
exit /b %result%
