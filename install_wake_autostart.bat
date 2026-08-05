@echo off
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"

set "PROJECT_DIR=%~dp0"
set "PROJECT_DIR=%PROJECT_DIR:~0,-1%"
set "SILENT_BAT=%PROJECT_DIR%\start_wake_listener_silent.bat"
set "HIDDEN_VBS=%PROJECT_DIR%\start_wake_listener_hidden.vbs"
set "TASK_NAME=JARVIS Wake Listener"

echo ==========================================
echo   Install JARVIS Wake Listener at Login
echo ==========================================
echo.

if not exist "%SILENT_BAT%" (
    echo [ERROR] Missing: %SILENT_BAT%
    pause
    exit /b 1
)

if not exist "%PROJECT_DIR%\.venv\Scripts\python.exe" (
    echo [ERROR] .venv not found — set up the project environment first.
    pause
    exit /b 1
)

:: --- 1) Task Scheduler (primary — most reliable) ---
:: Delay 20s after login so the microphone stack is ready
schtasks /Delete /TN "%TASK_NAME%" /F >nul 2>&1

schtasks /Create /TN "%TASK_NAME%" /SC ONLOGON /RL LIMITED /F ^
  /TR "cmd.exe /c \"\"%SILENT_BAT%\"\"" ^
  /DELAY 0000:20

if errorlevel 1 (
    echo [WARN] Task Scheduler install failed — trying Startup folder fallback...
    goto startup_folder
)

echo [OK] Scheduled task created: "%TASK_NAME%"
echo      Runs 20 seconds after you sign in to Windows.
echo.

:: --- 2) Startup folder shortcut (runs every login, no admin required) ---
:startup_folder
set "STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
set "LINK=%STARTUP%\JARVIS Wake Listener.lnk"

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$s = (New-Object -ComObject WScript.Shell).CreateShortcut('%LINK%');" ^
  "$s.TargetPath = 'wscript.exe';" ^
  "$s.Arguments = '\"\"%HIDDEN_VBS%\"\"';" ^
  "$s.WorkingDirectory = '%PROJECT_DIR%';" ^
  "$s.WindowStyle = 7;" ^
  "$s.Description = 'JARVIS microphone wake listener';" ^
  "$s.Save()"

if errorlevel 1 (
    echo [WARN] Startup shortcut could not be created.
) else (
    echo [OK] Startup shortcut: %LINK%
)

:: Mark installed so start_wake_listener.bat does not prompt every time
echo installed> "%PROJECT_DIR%\logs\.wake_autostart_installed"

echo.
echo Wake listener will start automatically when you log in to Windows.
echo To remove: run uninstall_wake_autostart.bat
echo.
if /i not "%~1"=="--quiet" pause
exit /b 0
