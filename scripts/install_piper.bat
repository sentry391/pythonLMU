@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0.."
if not defined LOCALAPPDATA goto failed
call "%~dp0..\find_python.bat"
if errorlevel 1 goto failed
echo Instalacion opcional de Piper y voces en espanol.
set "PIPER_MENU=--choose"
if defined LMU_NO_PAUSE set "PIPER_MENU="
echo Solo la instalacion necesita Internet.
%LMU_PY% -I "%~dp0..\src\narrador_lmu\piper_setup.py" %PIPER_MENU%
if errorlevel 2 exit /b 2
if errorlevel 1 goto failed
echo Prueba correcta. En Overlay, pulsa Detectar voces instaladas y elige Piper.
if not defined LMU_NO_PAUSE pause
exit /b 0
:failed
echo Error al preparar Piper. Las voces de Windows siguen disponibles.
if not defined LMU_NO_PAUSE pause
exit /b 1
