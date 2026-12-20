@echo off
setlocal
cd /d "%~dp0"
echo pythonLMU - instalando voz neural en castellano para el narrador
call "%~dp0find_python.bat"
if errorlevel 1 goto failed
%LMU_PY% -m pip install "piper-tts>=1.2"
if errorlevel 1 goto failed
%LMU_PY% scripts\instalar_voz_neural.py
if errorlevel 1 goto failed
echo.
echo Listo. Abre el programa y en Overlay ^> Configuracion de voz pulsa "Detectar voces instaladas".
echo Las voces que empiezan por "Neural" son las nuevas.
if not defined LMU_NO_PAUSE pause
exit /b 0
:failed
echo No se pudo instalar la voz neural. Revisa los mensajes de arriba.
if not defined LMU_NO_PAUSE pause
exit /b 1
