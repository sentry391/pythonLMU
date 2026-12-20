@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0.."
if not defined LOCALAPPDATA goto failed
call "%~dp0..\find_python.bat"
if errorlevel 1 goto failed
echo Instalacion opcional de Piper y de la voz es_ES-davefx-medium.
echo Solo la instalacion necesita Internet.
%LMU_PY% -I "%~dp0..\src\narrador_lmu\piper_setup.py"
if errorlevel 1 goto failed
echo Prueba correcta. En Overlay, pulsa Detectar voces instaladas y elige Piper.
if not defined LMU_NO_PAUSE pause
exit /b 0
:failed
echo Error al preparar Piper. Las voces de Windows siguen disponibles.
if not defined LMU_NO_PAUSE pause
exit /b 1
