@echo off
chcp 65001 >nul
set PYTHONUTF8=1
"F:\codex\CLI-Anything\.venv\Scripts\cli-anything-wechat-public.exe" production start --jobs 8
pause
