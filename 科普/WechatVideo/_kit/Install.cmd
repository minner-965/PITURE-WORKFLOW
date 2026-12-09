@echo off
setlocal
chcp 65001 >nul
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0restore.ps1" -Destination "%~1"
if errorlevel 1 goto failed
echo.
echo Done.
if "%~1"=="" pause
exit /b 0
:failed
echo.
echo Restore stopped. See the message above. The same command can resume.
if "%~1"=="" pause
exit /b 1
