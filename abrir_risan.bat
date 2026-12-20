@echo off
REM Lanzador de los accesos directos de RISAN LMU Director (Risan Apps).
REM Si el programa no arranca, avisa con una ventana y abre el informe.
setlocal
cd /d "%~dp0"
set "LMU_NO_PAUSE=1"
call "%~dp0start.bat" %*
if errorlevel 1 (
    powershell -NoProfile -WindowStyle Hidden -Command "Add-Type -AssemblyName PresentationFramework; [void][System.Windows.MessageBox]::Show('RISAN LMU Director no ha podido arrancar. Ahora se abre el informe: mandaselo a Claude para arreglarlo.','Risan Apps','OK','Warning')"
    if exist "logs\startup_imgui.log" start "" notepad "logs\startup_imgui.log"
)
exit /b 0
