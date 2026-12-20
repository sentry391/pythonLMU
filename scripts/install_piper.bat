@echo off
setlocal
cd /d "%~dp0.."
if not defined LOCALAPPDATA goto failed
call "%~dp0..\find_python.bat" base
if errorlevel 1 goto failed
set "PIPER_HOME=%LOCALAPPDATA%\PythonLMU\piper"
set "PIPER_PY=%PIPER_HOME%\venv\Scripts\python.exe"
echo Instalacion opcional de Piper y de la voz es_ES-davefx-medium.
echo Solo la instalacion necesita Internet.
%LMU_PY% -I -m venv "%PIPER_HOME%\venv"
if errorlevel 1 goto failed
"%PIPER_PY%" -I -m pip install --only-binary=:all: piper-tts==1.9.2
if errorlevel 1 goto failed
"%PIPER_PY%" -I -m pip check
if errorlevel 1 goto failed
"%PIPER_PY%" -I -m piper_tts.download_voices --data-dir "%PIPER_HOME%\voices" es_ES-davefx-medium
if errorlevel 1 goto failed
"%PIPER_PY%" -I "src\narrador_lmu\piper_worker.py" "%PIPER_HOME%\voices\es_ES-davefx-medium.onnx" --check
if errorlevel 1 goto failed
echo Prueba correcta. En Overlay, pulsa Detectar voces instaladas y elige Piper.
if not defined LMU_NO_PAUSE pause
exit /b 0
:failed
echo Error al preparar Piper. Las voces de Windows siguen disponibles.
if not defined LMU_NO_PAUSE pause
exit /b 1
