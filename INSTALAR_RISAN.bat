@echo off
setlocal EnableExtensions
title Risan Apps - Instalando RISAN LMU Director
echo.
echo  ==============================================
echo     RISAN LMU Director  ^|  Risan Apps
echo     Instalacion automatica: no hace falta tocar nada
echo  ==============================================
echo.
set "SRC=%~dp0"
if not exist "%SRC%src\main_imgui.py" goto not_extracted
set "DEST=%LOCALAPPDATA%\Risan Apps\RISAN LMU Director"
set "LMU_NO_PAUSE=1"

REM ---- 1. Copiar el programa a su carpeta fija ------------------------
echo [1/5] Copiando el programa a su carpeta...
if not exist "%DEST%" mkdir "%DEST%"
if exist "%DEST%\start_mock.bat" del /q "%DEST%\start_mock.bat"
robocopy "%SRC%." "%DEST%" /E /R:1 /W:1 /NFL /NDL /NJH /NJS /NP /XD .venv __pycache__ logs reports /XF stream_deck_clave.txt campeonato.json >nul
if errorlevel 8 goto failed
cd /d "%DEST%"
powershell -NoProfile -Command "Get-ChildItem -LiteralPath $env:DEST -Recurse -File | Unblock-File -ErrorAction SilentlyContinue" >nul 2>&1

REM ---- 2. Python 3.12 (solo si falta) -----------------------------------
echo [2/5] Comprobando Python...
set "PY312=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if exist ".venv\Scripts\python.exe" (
    call "%DEST%\find_python.bat" >nul 2>&1
    if not errorlevel 1 goto python_ready
    echo    El entorno anterior no sirve; se crea de nuevo.
    rmdir /s /q ".venv"
)
call "%DEST%\find_python.bat" base >nul 2>&1
if not errorlevel 1 goto make_venv
if exist "%PY312%" goto use_py312
echo    Descargando Python 3.12 de python.org (unos 27 MB)...
powershell -NoProfile -Command "$ProgressPreference='SilentlyContinue'; [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -UseBasicParsing 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe' -OutFile (Join-Path $env:TEMP 'risan-python-3.12.10.exe')"
if errorlevel 1 goto no_python
echo    Instalando Python (solo para tu usuario, sin permisos de administrador)...
"%TEMP%\risan-python-3.12.10.exe" /quiet InstallAllUsers=0 PrependPath=0 Include_launcher=0 Include_test=0 Include_doc=0 Shortcuts=0 AssociateFiles=0
del /q "%TEMP%\risan-python-3.12.10.exe" >nul 2>&1
if not exist "%PY312%" goto no_python
:use_py312
set LMU_PY="%PY312%"
:make_venv
%LMU_PY% -m venv ".venv"
if errorlevel 1 goto failed
:python_ready
echo    Python listo.

REM ---- 3. Bibliotecas del programa --------------------------------------
echo [3/5] Instalando lo que necesita el programa (unos minutos)...
call "%DEST%\install.bat" --lite > "%DEST%\instalacion.log" 2>&1
if errorlevel 1 goto failed_log
echo    Listo.

REM ---- 4. Voz del narrador ----------------------------------------------
echo [4/5] Descargando la voz natural del narrador (espanol e ingles)...
call "%DEST%\instalar_voz_neural.bat" >> "%DEST%\instalacion.log" 2>&1
if errorlevel 1 (echo    No se pudo descargar; el narrador usara la voz de Windows.) else (echo    Listo.)

REM ---- 5. Accesos directos ----------------------------------------------
echo [5/5] Creando los accesos directos...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$d=$env:DEST; $w=New-Object -ComObject WScript.Shell; $menu=Join-Path ([Environment]::GetFolderPath('Programs')) 'Risan Apps'; New-Item -ItemType Directory -Force -Path $menu | Out-Null; foreach($dir in @([Environment]::GetFolderPath('Desktop'), $menu)){ Remove-Item -Force -ErrorAction SilentlyContinue (Join-Path $dir 'RISAN LMU Director (DEMO).lnk'); $l=$w.CreateShortcut((Join-Path $dir 'RISAN LMU Director.lnk')); $l.TargetPath=(Join-Path $d 'abrir_risan.bat'); $l.WorkingDirectory=$d; $l.IconLocation=(Join-Path $d 'risan.ico'); $l.WindowStyle=7; $l.Save() }; $l=$w.CreateShortcut((Join-Path $menu 'Desinstalar RISAN LMU Director.lnk')); $l.TargetPath=(Join-Path $d 'DESINSTALAR_RISAN.bat'); $l.WorkingDirectory=$d; $l.Save()"
if errorlevel 1 echo    No se pudieron crear los accesos directos.

echo.
echo  Instalacion terminada. Ahora se abre RISAN LMU Director.
echo  La proxima vez usa el icono "RISAN LMU Director" del escritorio.
echo  (Puedes borrar la carpeta que descargaste: el programa ya esta instalado.)
echo.
start "" /min "%DEST%\abrir_risan.bat"
timeout /t 8 >nul
exit /b 0

:not_extracted
echo  Primero hay que descomprimir el ZIP:
echo  clic derecho en el ZIP ^> "Extraer todo" y despues doble clic en INSTALAR_RISAN.bat
pause
exit /b 1

:no_python
echo.
echo  No se pudo descargar o instalar Python. Comprueba que tienes internet
echo  y vuelve a hacer doble clic en INSTALAR_RISAN.bat.
pause
exit /b 1

:failed_log
echo.
echo  Algo ha fallado instalando las bibliotecas. Se abre el informe:
echo  mandaselo a Claude para arreglarlo.
start "" notepad "%DEST%\instalacion.log"
pause
exit /b 1

:failed
echo.
echo  La instalacion ha fallado. Revisa los mensajes de arriba.
pause
exit /b 1
