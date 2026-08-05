@echo off
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"

echo ==========================================
echo    JARVIS Windows App Builder  v3.0
echo ==========================================
echo.

if /i "%CD%"=="C:\Windows\System32" (
    echo [ERROR] Do not run this from System32. Open the project folder and double-click build_app.bat.
    pause
    exit /b 1
)

:: ---------------------------------------------------------------------------
:: 1) Resolve a real python.exe (3.12 ^> 3.11 ^> 3.10). Avoids multi-token
::    PYTHON_CMD bugs and works reliably with "python -m venv".
:: ---------------------------------------------------------------------------
set "PY_EXE="
for %%V in (3.12 3.11 3.10) do (
    if not defined PY_EXE (
        for /f "delims=" %%I in ('py -%%V -c "import sys; print(sys.executable)" 2^>nul') do set "PY_EXE=%%I"
    )
)

if not defined PY_EXE (
    echo [ERROR] No Python 3.10, 3.11, or 3.12 found via the "py" launcher.
    echo          Install Python 3.12 from https://www.python.org/downloads/
    echo          Enable "py launcher" and "Add python.exe to PATH" in the installer.
    pause
    exit /b 1
)

echo [OK] Python interpreter:
echo      !PY_EXE!
echo.

:: ---------------------------------------------------------------------------
:: 2) Virtual environment (isolated build — avoids wrong packages / PyInstaller)
:: ---------------------------------------------------------------------------
set "VENV_PY=%~dp0.venv\Scripts\python.exe"
if not exist "!VENV_PY!" (
    echo [INFO] Creating local virtual environment ".venv" ...
    "!PY_EXE!" -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Failed to create .venv
        pause
        exit /b 1
    )
)

if not exist "!VENV_PY!" (
    echo [ERROR] .venv\Scripts\python.exe missing after venv create.
    pause
    exit /b 1
)

echo [INFO] Using venv Python: !VENV_PY!
echo.

:: UTF-8 + predictable browser cache for Playwright on the build machine
set "PYTHONUTF8=1"
set "PLAYWRIGHT_BROWSERS_PATH=%USERPROFILE%\AppData\Local\ms-playwright"

:: ---------------------------------------------------------------------------
:: 3) Upgrade installers
:: ---------------------------------------------------------------------------
echo [INFO] Upgrading pip, setuptools, wheel ...
"!VENV_PY!" -m pip install --upgrade pip setuptools wheel
if errorlevel 1 (
    echo [ERROR] pip upgrade failed.
    pause
    exit /b 1
)

echo [INFO] Installing PyInstaller (pinned in requirements; ensure present) ...
"!VENV_PY!" -m pip install --upgrade "pyinstaller>=6.0"
if errorlevel 1 (
    echo [ERROR] PyInstaller install failed.
    pause
    exit /b 1
)

:: ---------------------------------------------------------------------------
:: 4) PyAudio (common Windows pain point)
:: ---------------------------------------------------------------------------
echo [INFO] Installing PyAudio ...
"!VENV_PY!" -m pip install pyaudio
if errorlevel 1 (
    echo [WARN] pip install pyaudio failed — trying pipwin fallback ...
    "!VENV_PY!" -m pip install pipwin
    if not errorlevel 1 (
        "!VENV_PY!" -m pipwin install pyaudio
    )
    if errorlevel 1 (
        echo [WARN] PyAudio still not installed. Build may fail if JARVIS imports it at collect time.
        echo        You can install a matching wheel manually, then re-run this script.
    )
)

:: ---------------------------------------------------------------------------
:: 5) Full dependency tree
:: ---------------------------------------------------------------------------
echo [INFO] Installing requirements.txt ...
"!VENV_PY!" -m pip install -r requirements.txt
if errorlevel 1 (
    echo [ERROR] requirements.txt install failed. Fix the error above, then re-run.
    pause
    exit /b 1
)

echo [INFO] Verifying search dependency (ddgs / duckduckgo_search) ...
"!VENV_PY!" -c "from importlib.util import find_spec; assert find_spec('ddgs') or find_spec('duckduckgo_search'); print('OK: search module found')"
if errorlevel 1 (
    echo [ERROR] Neither ddgs nor duckduckgo_search is importable in .venv.
    echo         Run: "!VENV_PY!" -m pip install ddgs
    pause
    exit /b 1
)

:: ---------------------------------------------------------------------------
:: 6) Playwright browser (runtime still uses user cache unless you bundle differently)
:: ---------------------------------------------------------------------------
echo [INFO] Installing Playwright Chromium ...
"!VENV_PY!" -m playwright install chromium
if errorlevel 1 (
    echo [WARN] playwright install chromium failed. The .exe may still build; browser features may break until you run:
    echo        "!VENV_PY!" -m playwright install chromium
)

:: ---------------------------------------------------------------------------
:: 7) Clean previous onedir output
:: ---------------------------------------------------------------------------
echo [INFO] Cleaning old build\ and dist\JARVIS\ ...
if exist "dist\JARVIS" rmdir /s /q "dist\JARVIS"
if exist "build" rmdir /s /q "build"

:: ---------------------------------------------------------------------------
:: 8) PyInstaller
:: ---------------------------------------------------------------------------
echo.
echo [INFO] Running PyInstaller (onedir: dist\JARVIS\JARVIS.exe^) ...
echo.
"!VENV_PY!" -m PyInstaller --clean --noconfirm jarvis.spec
if errorlevel 1 (
    echo.
    echo [ERROR] PyInstaller build failed. Scroll up for the first Python traceback.
    echo         Tip: run "!VENV_PY!" -m PyInstaller --clean jarvis.spec from this folder for a shorter log.
    pause
    exit /b 1
)

echo.
echo ==========================================
echo [SUCCESS] Build complete.
echo   Folder:  %~dp0dist\JARVIS\
echo   Launch:  JARVIS.exe
echo ==========================================
echo.
echo Copy the whole "dist\JARVIS" folder when moving to another PC (not only the .exe^).
echo.
pause
exit /b 0
