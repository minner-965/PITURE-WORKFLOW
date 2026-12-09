@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PYTHONNOUSERSITE=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "PYTHONPATH=%~dp0tools\pylib;%~dp0scripts"
"%~dp0tools\python\python.exe" -B -X utf8 "%~dp0scripts\start.py" %*
exit /b %errorlevel%
