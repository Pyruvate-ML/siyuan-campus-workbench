@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run setup.cmd first.
  pause
  exit /b 1
)
echo Siyuan demo: http://127.0.0.1:8091
echo Press Ctrl+C to stop.
".venv\Scripts\python.exe" src\run.py --demo --port 8091 --data-dir "%~dp0.runtime\demo"
if errorlevel 1 pause
