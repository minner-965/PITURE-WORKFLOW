@echo off
setlocal
"%~dp0_kit\runtime\native\powershell\pwsh.exe" -NoProfile -File "%~dp0work\hyperframes-tools\hyperframes.ps1" preview "%~dp0_kit\qa\hyperframes" --port 3061 --background %*
set "result=%ERRORLEVEL%"
if not "%result%"=="0" if "%~1"=="" pause
exit /b %result%
