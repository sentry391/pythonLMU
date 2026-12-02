@echo off
cd /d "%~dp0"

echo.
echo ========================================
echo LMU Broadcasting - DEMO Mode (no LMU)
echo ========================================
echo.

py -3.12 --version

echo.
echo Installing dependencies...
py -3.12 -m pip install -r requirements.txt
echo.
echo Starting LMU Broadcasting with demo data...
py -3.12 -m src.main_imgui --mock

pause