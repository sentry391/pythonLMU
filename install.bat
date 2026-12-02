@echo off
setlocal
cd /d "%~dp0"
py -3.12 --version
if errorlevel 1 goto failed
py -3.12 -m pip install -r requirements.txt
if errorlevel 1 goto failed
py -3.12 -m pip check
if errorlevel 1 goto failed
echo Installation complete.
pause
exit /b 0
:failed
echo Installation failed. Check the messages above.
pause
exit /b 1
