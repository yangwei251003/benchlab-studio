@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "PROFILE=full"
if not "%~1"=="" set "PROFILE="
if /i "%~1"=="mcp" set "PROFILE=mcp"
if /i "%~1"=="core" set "PROFILE=core"
if /i "%~1"=="dev" set "PROFILE=dev"
if /i "%~1"=="full" set "PROFILE=full"
if not defined PROFILE (
    echo Choose core, full, dev, or mcp.
    exit /b 2
)
py -3.12 -V >nul 2>nul
if errorlevel 1 (
    python -X utf8 tools\bootstrap.py %PROFILE%
) else (
    py -3.12 -X utf8 tools\bootstrap.py %PROFILE%
)
if errorlevel 1 (
    echo Install did not finish. Check docs\INSTALL.md and the error above.
    if "%~1"=="" pause
    exit /b 1
)
echo Done. Open start.cmd to run BenchLab Studio.
if "%~1"=="" pause
exit /b 0
