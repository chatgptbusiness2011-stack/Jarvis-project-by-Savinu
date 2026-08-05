@echo off
setlocal EnableExtensions
cd /d "%~dp0"

set "TASK_NAME=JARVIS Wake Listener"
set "LINK=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\JARVIS Wake Listener.lnk"

schtasks /Delete /TN "%TASK_NAME%" /F >nul 2>&1
if exist "%LINK%" del /f "%LINK%"
for %%F in ("%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\JARVIS Wake Listener.lnk") do if exist %%F del /f %%F
if exist "logs\.wake_autostart_installed" del /f "logs\.wake_autostart_installed"

echo [OK] JARVIS wake autostart removed.
pause
