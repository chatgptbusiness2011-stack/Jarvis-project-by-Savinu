@echo off
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"

if not exist "jarvis_hud.py" exit /b 1
if not exist ".venv\Scripts\python.exe" exit /b 1

set "PY_EXE="
if exist ".venv-wake\Scripts\python.exe" (
    set "PY_EXE=%~dp0.venv-wake\Scripts\python.exe"
    goto ensure_deps
)

for /f "delims=" %%I in ('py -3.13 -c "import sys; print(sys.executable)" 2^>nul') do set "PY_EXE=%%I"
if not defined PY_EXE exit /b 1

if not exist ".venv-wake\Scripts\python.exe" (
    "!PY_EXE!" -m venv .venv-wake >nul 2>&1
    set "PY_EXE=%~dp0.venv-wake\Scripts\python.exe"
)

:ensure_deps
if not exist ".venv-wake\Scripts\python.exe" exit /b 1
"!PY_EXE!" -m pip install -q -r "%~dp0wake_requirements.txt" >nul 2>&1

start "" /MIN "!PY_EXE!" "%~dp0wake_launcher.py"
exit /b 0
