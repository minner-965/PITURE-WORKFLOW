@echo off
setlocal
set "OPENBLAS_NUM_THREADS=1"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PYTHONPATH=%USERPROFILE%\Documents\Codex\2026-11-24\h\work\revision-tools\pylib;%PYTHONPATH%"
set "mixcut_python=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
"%mixcut_python%" -u -X utf8 "%~dp0work\wanwuhui_1125\produce_final.py" %*
exit /b %errorlevel%
