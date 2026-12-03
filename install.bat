@echo off
setlocal
cd /d "%~dp0"
set "REQUIREMENTS=requirements.txt"
if /i "%~1"=="--lite" set "REQUIREMENTS=requirements-lite.txt"
if exist ".venv\Scripts\python.exe" goto install
call "%~dp0find_python.bat" base
if errorlevel 1 goto failed
%LMU_PY% -m venv ".venv"
if errorlevel 1 goto failed
:install
call "%~dp0find_python.bat"
if errorlevel 1 goto failed
%LMU_PY% -c "import sys; print('Python:', sys.executable, sys.version)"
if errorlevel 1 goto failed
%LMU_PY% -m pip install -r "%REQUIREMENTS%"
if errorlevel 1 goto failed
%LMU_PY% -m pip check
if errorlevel 1 goto failed
%LMU_PY% -c "import src.main_imgui; import ui.imgui_dashboard; import src.main_autonomous; print('Application imports OK')"
if errorlevel 1 goto failed
echo Installation complete.
if not defined LMU_NO_PAUSE pause
exit /b 0
:failed
echo Installation failed. Check the messages above.
if not defined LMU_NO_PAUSE pause
exit /b 1
