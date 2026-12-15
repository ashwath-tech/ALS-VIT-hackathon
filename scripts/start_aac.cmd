@echo off
setlocal
cd /d "%~dp0.."
set "PYTHONPATH=%CD%\src"
if not exist ".venv-aac\Scripts\python.exe" (
  echo Missing .venv-aac. See AAC_WINDOWS.md for offline setup.
  exit /b 1
)
".venv-aac\Scripts\python.exe" -s -m continuum.aac %*
