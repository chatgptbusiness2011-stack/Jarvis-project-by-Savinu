@echo off
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"

echo ==========================================
echo   JARVIS Wake Listener  (always-on mic)
echo ==========================================
echo.

if not exist "jarvis_hud.py" (
    echo [ERROR] jarvis_hud.py not found in this folder.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] .venv not found — set up the project environment first.
    pause
    exit /b 1
)

set "PY_EXE="

:: 1) Dedicated wake venv (recommended)
if exist ".venv-wake\Scripts\python.exe" (
    set "PY_EXE=.venv-wake\Scripts\python.exe"
    goto have_python
)

:: 2) Python 3.13 — works with pvporcupine 1.x without Picovoice API key
for /f "delims=" %%I in ('py -3.13 -c "import sys; print(sys.executable)" 2^>nul') do set "PY_EXE=%%I"
if defined PY_EXE goto have_python

:: 3) Project build venv
if exist ".venv\Scripts\python.exe" set "PY_EXE=.venv\Scripts\python.exe"
if defined PY_EXE goto have_python

:: 4) Any other Python
for %%V in (3.12 3.11 3.10) do (
    if not defined PY_EXE (
        for /f "delims=" %%I in ('py -%%V -c "import sys; print(sys.executable)" 2^>nul') do set "PY_EXE=%%I"
    )
)

:have_python
if not defined PY_EXE (
    echo [ERROR] No Python found. Install Python 3.13 from python.org
    pause
    exit /b 1
)

echo [INFO] Python: !PY_EXE!

if not exist ".venv-wake\Scripts\python.exe" (
    echo [INFO] Creating .venv-wake for the microphone listener...
    "!PY_EXE!" -m venv .venv-wake
    set "PY_EXE=%~dp0.venv-wake\Scripts\python.exe"
)

echo [INFO] Installing wake listener dependencies...
"!PY_EXE!" -m pip install -q --upgrade pip
"!PY_EXE!" -m pip install -q -r wake_requirements.txt
if errorlevel 1 (
    echo [ERROR] Failed to install wake_requirements.txt
    pause
    exit /b 1
)

echo.
echo [IMPORTANT] Microphone permission is for PYTHON, not the JARVIS HUD.
echo             If clap/voice never worked, run test_microphone.bat first.
echo.

echo [INFO] Starting wake listener (background)...
start "JARVIS Wake Listener" /MIN "!PY_EXE!" "%~dp0wake_launcher.py"

timeout /t 3 /nobreak >nul

findstr /C:"Listening" "logs\wake_listener.log" >nul 2>&1
if errorlevel 1 (
    echo [WARN] Listener may not have started. Check logs\wake_listener.log
    echo        Run test_microphone.bat then try again.
) else (
    echo [OK] Microphone listener is running and listening.
)

echo.
echo      - Say "Jarvis" or double-clap to open the JARVIS HUD
echo      - Triple-clap starts hand cursor control + air typing (background, no GUI)
echo      - Log: logs\wake_listener.log
echo.

:: Enable login autostart by default (once)
if not exist "logs\.wake_autostart_installed" (
    echo [INFO] Enabling wake listener at Windows login ^(default^)...
    call "%~dp0install_wake_autostart.bat" --quiet
) else (
    echo [OK] Wake listener is set to start automatically at Windows login.
)

echo Mic settings: open_microphone_settings.bat
echo.
pause
