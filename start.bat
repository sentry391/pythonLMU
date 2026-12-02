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
if errorlevel 1 goto failed
py -3.12 -m pip check
if errorlevel 1 goto failed
py -3.12 -c "import imgui_bundle, requests, websockets, loguru, numpy, torch, sklearn, PyQt6.QtCore"
if errorlevel 1 goto failed
echo.
echo Starting LMU Broadcasting...
py -3.12 -m src.main_imgui

if errorlevel 1 goto failed
pause
exit /b 0

:failed
echo Startup failed. Run install.bat if dependencies are missing.
pause
exit /b 1
