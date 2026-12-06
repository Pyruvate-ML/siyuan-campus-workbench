@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if not errorlevel 1 (
  py -3 -m venv .venv
  goto installed_venv
)
where python >nul 2>nul
if not errorlevel 1 (
  python -m venv .venv
  goto installed_venv
)
set "SIYUAN_PYTHON=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if exist "%SIYUAN_PYTHON%" (
  "%SIYUAN_PYTHON%" -m venv .venv
  goto installed_venv
)
echo Python 3.10 or newer is required. Install Python and run setup.cmd again.
pause
exit /b 1
:installed_venv
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -c "import sys; assert sys.version_info >= (3,10), 'Python 3.10 or newer is required'"
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip install -r src\requirements.txt
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m playwright install chromium
if errorlevel 1 goto failed
echo Setup completed. Run start.cmd or demo.cmd.
pause
exit /b 0
:failed
echo Setup failed. See the error above. Check Python version and network access.
pause
exit /b 1
