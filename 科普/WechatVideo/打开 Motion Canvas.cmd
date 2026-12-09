@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0work\account-series\motion-canvas-studio\Start-Studio.ps1" %*
if errorlevel 1 pause
