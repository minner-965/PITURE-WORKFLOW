@echo off
setlocal
"%~dp0_kit\runtime\native\powershell\pwsh.exe" -NoProfile -File "%~dp0_kit\Start-ArticleExporter.ps1" %*
set "result=%ERRORLEVEL%"
if not "%result%"=="0" if "%~1"=="" pause
exit /b %result%
