@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
    echo Run install.cmd first. See docs\INSTALL.md.
    pause
    exit /b 1
)
.venv\Scripts\python.exe -X utf8 -c "from lab.desk import Desk"
if errorlevel 1 (
    echo Run install.cmd full to repair the environment.
    pause
    exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" -X utf8 "%~dp0main.py"
