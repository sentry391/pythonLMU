@echo off
setlocal
cd /d "%~dp0"
if not exist "src\narrador_lmu\embedded.py" (
    echo NarradorLMU package missing. See docs\EMBEDDED_NARRATOR.md.
    if not defined LMU_NO_PAUSE pause
    exit /b 1
)
set "PYTHONLMU_EMBEDDED_NARRATOR=1"
call "%~dp0start.bat" %*
exit /b %errorlevel%
