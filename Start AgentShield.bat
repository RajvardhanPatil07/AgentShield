@echo off
setlocal
cd /d "%~dp0" || goto failed
set "APP=bin\agentshield.exe"
if not exist "%APP%" (
  if not exist Cargo.toml goto missing
  where cargo >nul 2>&1 || goto missing
  cargo build --release --locked -p agentshield-app || goto failed
  set "APP=target\release\agentshield.exe"
)
"%APP%" check evidence || goto failed
"%APP%" open || goto failed
exit /b 0
:missing
echo Windows executable not found. Use Extract All on the complete submission ZIP.
echo The extracted folder must contain bin\agentshield.exe.
:failed
pause
exit /b 1
