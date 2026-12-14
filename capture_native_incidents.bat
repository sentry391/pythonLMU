@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" scripts\capture_native_incidents.py
) else (
  python scripts\capture_native_incidents.py
)
pause
