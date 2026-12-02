@echo off
cd /d "%~dp0"

echo.
echo ========================================
echo LMU Broadcasting - DEMO Mode (no LMU)
echo ========================================
echo.

call "%~dp0find_python.bat"
if errorlevel 1 goto failed
%LMU_PY% -m pip check
if errorlevel 1 goto failed
%LMU_PY% -c "import imgui_bundle, requests, websockets, loguru, numpy, sklearn"
if errorlevel 1 goto failed
echo.
echo Starting LMU Broadcasting with demo data...
%LMU_PY% -m src.main_imgui --mock

if errorlevel 1 goto failed
pause
exit /b 0

:failed
echo Startup failed. Run install.bat if dependencies are missing.
pause
exit /b 1
