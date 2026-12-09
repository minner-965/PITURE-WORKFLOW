@echo off
call "%~dp0wwh.cmd" verify
set "result=%errorlevel%"
pause
exit /b %result%
