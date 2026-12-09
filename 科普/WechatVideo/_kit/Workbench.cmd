@echo off
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
"%~dp0runtime\python\python.exe" -B "%~dp0workbench.py" %*
set "WORK_RESULT=%ERRORLEVEL%"
if "%~1"=="" pause
exit /b %WORK_RESULT%
