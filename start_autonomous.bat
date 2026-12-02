@echo off
cd /d "%~dp0"

echo.
echo ========================================
echo LMU Broadcasting - Autonomous System
echo ========================================
echo.

REM Launch standalone executable if built, otherwise fall back to Python
if exist "dist\LMUAutonomous.exe" (
    set EXE=1
    set RUNNER=dist\LMUAutonomous.exe
) else (
    set EXE=0
    call "%~dp0find_python.bat"
    if errorlevel 1 goto failed
)

echo.
echo Options:
echo   1 - Run with mock data (no LMU needed)
echo   2 - Run with real LMU connection (DEFAULT)
echo   3 - Run with debug logging
echo   4 - Reset learning and run
echo.
echo Waiting 10 seconds for selection...
echo Press a key to choose, or wait for default...
echo.

choice /t 10 /d 2 /c 1234Q /n >nul 2>&1

if errorlevel 5 goto end
if errorlevel 4 goto reset
if errorlevel 3 goto debug
if errorlevel 2 goto real
if errorlevel 1 goto mock
goto end

:mock
echo.
echo Running with MOCK data...
if %EXE%==1 (
    "dist\LMUAutonomous.exe" --mock
) else (
    %LMU_PY% -m src.main_autonomous --mock
)
goto end

:real
echo.
echo Running with REAL LMU...
if %EXE%==1 (
    "dist\LMUAutonomous.exe"
) else (
    %LMU_PY% -m src.main_autonomous
)
goto end

:debug
echo.
echo Running with DEBUG logging...
if %EXE%==1 (
    "dist\LMUAutonomous.exe" --debug
) else (
    %LMU_PY% -m src.main_autonomous --debug
)
goto end

:reset
echo.
echo Resetting learning and running...
if %EXE%==1 (
    "dist\LMUAutonomous.exe" --mock --reset-learning
) else (
    %LMU_PY% -m src.main_autonomous --mock --reset-learning
)
goto end

:end
pause
exit /b 0
:failed
pause
exit /b 1