@echo off
rem AnimateSwap ComfyUI: standalone person-replacement workspace, port 8189 (MixCut used 8188). Keep this file ASCII-only.
cd /d %~dp0
set PYTHONUNBUFFERED=1
set PYTHONIOENCODING=utf-8
.\python_embeded\python.exe -s ComfyUI\main.py --windows-standalone-build --listen 127.0.0.1 --port 8189 --use-sage-attention --reserve-vram 1 --disable-auto-launch
