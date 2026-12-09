@echo off
"%~dp0..\..\_kit\runtime\python\python.exe" -B -X utf8 "%~dp0queue.py" %*
exit /b %errorlevel%

