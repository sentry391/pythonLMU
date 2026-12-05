@echo off
setlocal
cd /d "%~dp0"
set "SCRIPT=%~dp0scripts\capture_camera_info.py"
if not exist "%SCRIPT%" set "SCRIPT=%~dp0capture_camera_info.py"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" "%SCRIPT%" %*
) else (
  py -3 "%SCRIPT%" %*
)
pause
