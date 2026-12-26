@echo off
cd /d "%~dp0"
python app.py
if errorlevel 1 (
    echo.
    echo Marvel VFX Studio exited with an error. Press any key to close.
    pause >nul
)
