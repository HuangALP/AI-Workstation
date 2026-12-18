@echo off
setlocal
"%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" -I -B -X utf8 "%~dp0start.py" --stop
if errorlevel 1 pause
