@echo off
REM Called by launchers: set LMU_PY to a working Python 3.12 command.
set "LMU_PY="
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
