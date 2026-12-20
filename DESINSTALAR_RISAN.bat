@echo off
setlocal
title Risan Apps - Desinstalar RISAN LMU Director
echo Se van a quitar RISAN LMU Director, sus accesos directos y sus datos
echo (campeonato, resumenes y ajustes). Python no se toca.
choice /c SN /n /m "Seguro? S/N: "
if errorlevel 2 exit /b 0
set "DEST=%LOCALAPPDATA%\Risan Apps\RISAN LMU Director"
powershell -NoProfile -Command "$m=Join-Path ([Environment]::GetFolderPath('Programs')) 'Risan Apps'; $d=[Environment]::GetFolderPath('Desktop'); Remove-Item -Force -ErrorAction SilentlyContinue (Join-Path $d 'RISAN LMU Director.lnk'),(Join-Path $d 'RISAN LMU Director (DEMO).lnk'),(Join-Path $m 'RISAN LMU Director.lnk'),(Join-Path $m 'RISAN LMU Director (DEMO).lnk'),(Join-Path $m 'Desinstalar RISAN LMU Director.lnk')"
cd /d "%TEMP%"
start "" /min powershell -NoProfile -Command "Start-Sleep -Seconds 2; Remove-Item -Recurse -Force -LiteralPath $env:DEST -ErrorAction SilentlyContinue"
echo Desinstalado.
timeout /t 3 >nul
exit /b 0
