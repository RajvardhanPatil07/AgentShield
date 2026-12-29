@echo off
setlocal DisableDelayedExpansion
pushd "%~dp0" || exit /b 1

py -3 -E -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1
if not errorlevel 1 goto launch_py
python -E -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1
if not errorlevel 1 goto launch_python

echo Install Python 3.11 or newer from https://www.python.org/downloads/ and reopen AgentShield.
set "status=1"
goto finish

:launch_py
py -3 -E start.py
set "status=%errorlevel%"
goto finish

:launch_python
python -E start.py
set "status=%errorlevel%"

:finish
popd
if not "%status%"=="0" pause
exit /b %status%
