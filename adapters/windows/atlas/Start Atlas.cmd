@echo off
setlocal
cd /d "%~dp0"
set "PY=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if not exist "%PY%" (
 echo Atlas requires the local Codex Python runtime. Open Atlas.html for the offline snapshot.
 pause
 exit /b 1
)
"%PY%" -I -B -X utf8 "%~dp0start.py" --open
if errorlevel 1 pause
