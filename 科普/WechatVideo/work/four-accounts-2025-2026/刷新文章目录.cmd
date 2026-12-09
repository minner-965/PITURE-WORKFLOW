@echo off
setlocal
cd /d "%~dp0"
set "seriesPython=%~dp0..\..\_kit\runtime\python\python.exe"
"%seriesPython%" -B -X utf8 "%~dp0sync_reader.py"
if errorlevel 1 goto :failed
"%seriesPython%" -B -X utf8 "%~dp0queue.py" status >nul
if errorlevel 1 goto :failed
"%seriesPython%" -B -X utf8 "%~dp0collect_ordered_films.py"
"%seriesPython%" -B -X utf8 "%~dp0generate_article_index.py" --open
if errorlevel 1 goto :failed
exit /b 0
:failed
pause
exit /b 1
