@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo The project Python environment was not found.
    echo Follow the setup instructions in AIMAN_DEMO_GUIDE.md.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" "aiman_demo.py"
if errorlevel 1 pause
