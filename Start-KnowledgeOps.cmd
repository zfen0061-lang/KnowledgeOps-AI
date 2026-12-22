@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing. See docs\QUICKSTART.md
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -X utf8 -u "scripts\local_preview.py"
if errorlevel 1 pause
