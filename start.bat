@echo off
setlocal
cd /d "%~dp0"
if not exist "logs" mkdir "logs"
set "START_LOG=logs\startup_imgui.log"
echo RISAN LMU Director - arrancando
call "%~dp0find_python.bat"
if errorlevel 1 goto failed
%LMU_PY% -c "import sys; print('Python:', sys.executable, sys.version)" > "%START_LOG%" 2>&1
if errorlevel 1 goto failed
%LMU_PY% -c "import src.main_imgui; import ui.imgui_dashboard; print('Application imports OK')" >> "%START_LOG%" 2>&1
if errorlevel 1 goto failed
if /i "%~1"=="--check" goto success
echo Startup log: %START_LOG%
%LMU_PY% -X faulthandler -u -m src.main_imgui %* >> "%START_LOG%" 2>&1
if errorlevel 1 goto failed
:success
if /i "%~1"=="--check" type "%START_LOG%"
if not defined LMU_NO_PAUSE pause
exit /b 0
:failed
if exist "%START_LOG%" type "%START_LOG%"
echo Startup failed. See %START_LOG% for details.
if not defined LMU_NO_PAUSE pause
exit /b 1
