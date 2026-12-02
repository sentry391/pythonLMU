@echo off
cd /d "%~dp0"

echo.
echo ========================================
echo LMU Broadcasting - DEMO Mode (no LMU)
echo ========================================
echo.

py -3.12 --version
if errorlevel 1 goto failed
py -3.12 -m pip check
if errorlevel 1 goto failed
py -3.12 -c "import imgui_bundle, requests, websockets, loguru, numpy, torch, sklearn, PyQt6.QtCore"
if errorlevel 1 goto failed
echo.
echo Starting LMU Broadcasting with demo data...
py -3.12 -m src.main_imgui --mock

if errorlevel 1 goto failed
pause
exit /b 0

:failed
echo Startup failed. Run install.bat if dependencies are missing.
pause
exit /b 1
