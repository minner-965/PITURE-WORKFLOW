@echo off
call "%~dp0wwh.cmd" render 10
set "result=%errorlevel%"
pause
exit /b %result%
