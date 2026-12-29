@echo off
setlocal
cd /d "%~dp0"
set "APP=bin\agentshield.exe"
if not exist "%APP%" (
  cargo build --release --locked -p agentshield-app || goto failed
  set "APP=target\release\agentshield.exe"
)
"%APP%" check evidence || goto failed
"%APP%" open || goto failed
exit /b 0
:failed
pause
exit /b 1
