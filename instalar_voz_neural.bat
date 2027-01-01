@echo off
setlocal
cd /d "%~dp0"
echo RISAN LMU Director - instalando las voces Piper en castellano (DaveFX y SHARVARD)
if not defined LOCALAPPDATA goto failed
call "%~dp0find_python.bat"
if errorlevel 1 goto failed
rem Voces ya descargadas por la version anterior: se reutilizan.
if exist "%~dp0voices\*.onnx" (
    if not exist "%LOCALAPPDATA%\PythonLMU\piper\voices" mkdir "%LOCALAPPDATA%\PythonLMU\piper\voices"
    robocopy "%~dp0voices" "%LOCALAPPDATA%\PythonLMU\piper\voices" *.onnx *.onnx.json /NJH /NJS /NFL /NDL >nul
)
%LMU_PY% -I -c "import sys; sys.path.insert(0, r'%~dp0src'); from narrador_lmu.piper_setup import install, MODEL, SHARVARD; sys.exit(install((MODEL, SHARVARD)))"
if errorlevel 1 goto failed
echo.
echo Listo. Abre el programa: en Overlay ^> Configuracion de voz deja la voz en Automatica
echo o elige una que empiece por "Piper".
if not defined LMU_NO_PAUSE pause
exit /b 0
:failed
echo No se pudieron instalar las voces Piper. El narrador usara la voz de Windows.
if not defined LMU_NO_PAUSE pause
exit /b 1
