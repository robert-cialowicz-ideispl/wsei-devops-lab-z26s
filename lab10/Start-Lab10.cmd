@echo off
cd /d "%~dp0"
if "%~1"=="--classic" (
    python -B race.py --open
) else (
    python -B -m cloud.mission_control.controller --local --open
)
if errorlevel 1 pause
