@echo off
cd /d "%~dp0"

echo.
echo ========================================
echo LMU Broadcasting - Python Version (ImGui)
echo ========================================
echo.
echo Auto-detect: if LMU is running it connects,
echo otherwise it falls back to DEMO data automatically.
echo (or force demo with start_mock.bat)
echo.

REM Launch standalone executable if built, otherwise fall back to Python
if exist "dist\LMUBroadcasting.exe" (
    echo Starting LMU Broadcasting ^(standalone^)...
    start "" "dist\LMUBroadcasting.exe"
    pause
    exit /b 0
)

py -3.12 --version

echo.
echo Installing dependencies...
py -3.12 -m pip install -r requirements.txt
echo.
echo Starting LMU Broadcasting...
py -3.12 -m src.main_imgui

pause