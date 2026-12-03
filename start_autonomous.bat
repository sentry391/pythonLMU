@echo off
setlocal
cd /d "%~dp0"
call "%~dp0find_python.bat"
if errorlevel 1 goto failed
%LMU_PY% -c "import sys; print('Python:', sys.executable, sys.version); import src.main_autonomous"
if errorlevel 1 goto failed
if /i "%~1"=="--check" exit /b 0
if not "%~1"=="" goto arguments
echo.
echo LMU Broadcasting - Autonomous System
echo 1 - Mock data
echo 2 - Real LMU connection (default)
echo 3 - Debug logging
echo 4 - Reset learning and run in mock mode
echo Q - Quit
choice /t 10 /d 2 /c 1234Q /n
if errorlevel 5 goto success
if errorlevel 4 goto reset
if errorlevel 3 goto debug
if errorlevel 2 goto real
if errorlevel 1 goto mock
goto failed
:mock
%LMU_PY% -X faulthandler -u -m src.main_autonomous --mock
goto result
:real
%LMU_PY% -X faulthandler -u -m src.main_autonomous
goto result
:debug
%LMU_PY% -X faulthandler -u -m src.main_autonomous --debug
goto result
:reset
%LMU_PY% -X faulthandler -u -m src.main_autonomous --mock --reset-learning
goto result
:arguments
%LMU_PY% -X faulthandler -u -m src.main_autonomous %*
:result
if errorlevel 1 goto failed
:success
if not defined LMU_NO_PAUSE pause
exit /b 0
:failed
echo Autonomous startup or runtime failed. Check the messages and logs above.
if not defined LMU_NO_PAUSE pause
exit /b 1
