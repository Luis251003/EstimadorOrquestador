@echo off
setlocal
pushd "%~dp0..\frontend_ai" || exit /b 1
call npm.cmd run dev -- %*
set "resultado=%errorlevel%"
popd
if not "%resultado%"=="0" pause
exit /b %resultado%
