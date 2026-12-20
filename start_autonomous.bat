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
echo RISAN LMU Director - modo autonomo
echo 1 - Conexion con LMU (por defecto)
echo 2 - Con registro detallado
echo Q - Salir
choice /t 10 /d 1 /c 12Q /n
if errorlevel 3 goto success
if errorlevel 2 goto debug
if errorlevel 1 goto real
goto failed
:real
%LMU_PY% -X faulthandler -u -m src.main_autonomous
goto result
:debug
%LMU_PY% -X faulthandler -u -m src.main_autonomous --debug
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
