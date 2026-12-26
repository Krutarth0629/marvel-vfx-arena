@echo off
cd /d "%~dp0"
python serve_mobile.py
if errorlevel 1 (
    echo.
    echo Mobile Game Server exited with an error. Press any key to close.
    pause >nul
)
