@echo off
REM Resolve an explicit Python 3.12 x64 interpreter. No activation required.
set "LMU_PY="
if /i "%~1"=="base" goto base
if exist "%~dp0.venv\Scripts\python.exe" goto local
:base
py -3.12 -c "import sys,struct; assert sys.version_info[:2]==(3,12) and struct.calcsize('P')==8" >nul 2>&1
if not errorlevel 1 (
    set "LMU_PY=py -3.12"
    exit /b 0
)
python -c "import sys,struct; assert sys.version_info[:2]==(3,12) and struct.calcsize('P')==8" >nul 2>&1
if not errorlevel 1 (
    set "LMU_PY=python"
    exit /b 0
)
echo Python 3.12 64-bit was not found. Install it from python.org and enable PATH.
exit /b 1
:local
"%~dp0.venv\Scripts\python.exe" -c "import sys,struct; assert sys.version_info[:2]==(3,12) and struct.calcsize('P')==8" >nul 2>&1
if errorlevel 1 (
    echo Local Python environment is invalid. Rename .venv and run install.bat again.
    exit /b 1
)
set LMU_PY="%~dp0.venv\Scripts\python.exe"
exit /b 0
