@echo off
setlocal EnableExtensions
cd /d "%~dp0"

if not exist ".venv\Scripts\pythonw.exe" exit /b 1

start "" ".venv\Scripts\pythonw.exe" "%~dp0hand_cursor_control.py"
exit /b 0
