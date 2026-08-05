@echo off
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"

echo.
echo This test uses PYTHON to access your microphone.
echo JARVIS.exe does NOT need microphone permission.
echo.

set "PY_EXE="
if exist ".venv-wake\Scripts\python.exe" (
    set "PY_EXE=.venv-wake\Scripts\python.exe"
) else (
    for /f "delims=" %%I in ('py -3.13 -c "import sys; print(sys.executable)" 2^>nul') do set "PY_EXE=%%I"
    if not defined PY_EXE (
        echo [ERROR] Python not found. Run start_wake_listener.bat first.
        pause
        exit /b 1
    )
    if not exist ".venv-wake\Scripts\python.exe" (
        "!PY_EXE!" -m venv .venv-wake
        set "PY_EXE=%~dp0.venv-wake\Scripts\python.exe"
        "!PY_EXE!" -m pip install -q -r wake_requirements.txt
    )
)

"!PY_EXE!" "%~dp0test_microphone.py"
echo.
pause
