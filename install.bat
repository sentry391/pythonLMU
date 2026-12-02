@echo off
setlocal
cd /d "%~dp0"
call "%~dp0find_python.bat"
if errorlevel 1 goto failed
%LMU_PY% -m pip install -r requirements.txt
if errorlevel 1 goto failed
%LMU_PY% -m pip check
if errorlevel 1 goto failed
echo Installation complete.
pause
exit /b 0
:failed
echo Installation failed. Check the messages above.
pause
exit /b 1
