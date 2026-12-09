@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0cli-anything-mixcut.ps1" %*
exit /b %errorlevel%
