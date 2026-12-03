@echo off
setlocal
cd /d "%~dp0"
if /i "%~1"=="--check" (
    call "%~dp0start.bat" --check
) else (
    call "%~dp0start.bat" --mock %*
)
exit /b %errorlevel%
