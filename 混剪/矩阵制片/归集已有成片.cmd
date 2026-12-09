@echo off
setlocal
chcp 65001 >nul
"%~dp0..\WechatVideo\_kit\runtime\python\python.exe" -B -X utf8 "%~dp0workbench.py" sync
if errorlevel 1 (pause & exit /b 1)
