@echo off
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"

set "PROJECT_DIR=%~dp0"
set "PROJECT_DIR=%PROJECT_DIR:~0,-1%"
set "HIDDEN_VBS=%PROJECT_DIR%\start_hand_cursor_control_hidden.vbs"
set "SHORTCUT_NAME=Hand Cursor Control Enabler"

echo ==========================================
echo   Install "%SHORTCUT_NAME%" Shortcut
echo ==========================================
echo.

if not exist "%HIDDEN_VBS%" (
    echo [ERROR] Missing: %HIDDEN_VBS%
    pause
    exit /b 1
)

:: Desktop shortcut
set "DESKTOP_LINK=%USERPROFILE%\Desktop\%SHORTCUT_NAME%.lnk"

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$s = (New-Object -ComObject WScript.Shell).CreateShortcut('%DESKTOP_LINK%');" ^
  "$s.TargetPath = 'wscript.exe';" ^
  "$s.Arguments = '\"\"%HIDDEN_VBS%\"\"';" ^
  "$s.WorkingDirectory = '%PROJECT_DIR%';" ^
  "$s.WindowStyle = 7;" ^
  "$s.Description = 'Starts JARVIS hand cursor control + air typing in the background (no chat GUI).';" ^
  "$s.Save()"

if errorlevel 1 (
    echo [WARN] Desktop shortcut could not be created.
) else (
    echo [OK] Desktop shortcut: %DESKTOP_LINK%
)

:: Start Menu shortcut
set "START_MENU=%APPDATA%\Microsoft\Windows\Start Menu\Programs"
set "START_LINK=%START_MENU%\%SHORTCUT_NAME%.lnk"

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$s = (New-Object -ComObject WScript.Shell).CreateShortcut('%START_LINK%');" ^
  "$s.TargetPath = 'wscript.exe';" ^
  "$s.Arguments = '\"\"%HIDDEN_VBS%\"\"';" ^
  "$s.WorkingDirectory = '%PROJECT_DIR%';" ^
  "$s.WindowStyle = 7;" ^
  "$s.Description = 'Starts JARVIS hand cursor control + air typing in the background (no chat GUI).';" ^
  "$s.Save()"

if errorlevel 1 (
    echo [WARN] Start Menu shortcut could not be created.
) else (
    echo [OK] Start Menu shortcut: %START_LINK%
)

echo.
echo Double-click "%SHORTCUT_NAME%" any time to start hand cursor control
echo and air typing in the background — no JARVIS window will open.
echo (Triple-clap does the same thing without needing the shortcut.)
echo.
if /i not "%~1"=="--quiet" pause
exit /b 0
