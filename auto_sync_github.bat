@echo off
cd /d "%~dp0"
echo === Auto-Syncing Marvel VFX Project to GitHub ===
git status -s
git add -A
git diff --cached --quiet
if errorlevel 1 (
    for /f "tokens=1-3 delims=/ " %%a in ("%date%") do set D=%%a-%%b-%%c
    git commit -m "Auto sync Marvel VFX Arena (%D% %time:~0,5%)"
) else (
    echo No new changes to commit.
)
git push -u origin main
if errorlevel 1 (
    echo.
    echo Push failed. Check that origin remote is configured and you are signed in to GitHub.
    pause
) else (
    echo.
    echo Synced! GitHub Actions is now building your fresh Marvel-VFX-Arena.apk!
    pause
)
