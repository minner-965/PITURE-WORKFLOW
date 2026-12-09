@echo off
call "%~dp0wwh.cmd" init
set "result=%errorlevel%"
pause
exit /b %result%
