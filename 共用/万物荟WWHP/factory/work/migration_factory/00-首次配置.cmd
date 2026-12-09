@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1"
set "result=%ERRORLEVEL%"
if not "%result%"=="0" echo Setup returned %result%. See the message above.
if "%~1"=="" pause
exit /b %result%
