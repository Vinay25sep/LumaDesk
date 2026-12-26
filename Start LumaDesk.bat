@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Setting up LumaDesk for the first time. This takes about a minute...
  python -m venv .venv || goto fail
  ".venv\Scripts\python.exe" -m pip install -q -r requirements.txt || goto fail
)
start "" ".venv\Scripts\pythonw.exe" run.pyw
exit /b 0
:fail
echo Setup failed. Check that Python 3.12 or newer is installed and you are online.
rmdir /s /q .venv 2>nul
pause
