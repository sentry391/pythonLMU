# Build a private test candidate; do not publish automatically.
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
python -c "import sys,struct; assert sys.platform=='win32' and sys.version_info[:2]==(3,12) and struct.calcsize('P')==8"
if ($LASTEXITCODE -ne 0) { throw 'Windows Python 3.12 x64 required' }
python -m PyInstaller --noconfirm --clean --onedir --console --noupx --name PythonLMU --paths src --collect-all imgui_bundle --add-data "src/overlays_web:overlays_web" --exclude-module torch --exclude-module PyQt6 --exclude-module matplotlib --exclude-module seaborn packaging/portable_entry.py
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed' }
$dist = Join-Path (Get-Location) 'dist/PythonLMU'
Copy-Item 'config' $dist -Recurse -Force
Copy-Item 'MANUAL.md','CHANGELOG.md','BETA_TEST.md','packaging/PORTABLE.md' $dist
python -m pip freeze | Set-Content (Join-Path $dist 'build-environment.txt') -Encoding utf8
# Collect available distribution notices; review the native binaries and notices before redistribution.
$notice = Join-Path $dist 'third-party-notices'
New-Item -ItemType Directory -Force $notice | Out-Null
$site = python -c "import sysconfig; print(sysconfig.get_path('purelib'))"
if ($LASTEXITCODE -ne 0) { throw 'Cannot locate installed distribution notices' }
Get-ChildItem $site -Directory -Filter '*.dist-info' | ForEach-Object {
    $target = Join-Path $notice $_.Name
    $items = @(Get-ChildItem $_.FullName -File | Where-Object { $_.Name -match '^(LICENSE|LICENCE|COPYING|NOTICE)' })
    $licenses = Join-Path $_.FullName 'licenses'
    if ($items.Count -gt 0 -or (Test-Path $licenses)) {
        New-Item -ItemType Directory -Force $target | Out-Null
        $items | Copy-Item -Destination $target
        if (Test-Path $licenses) { Copy-Item $licenses $target -Recurse -Force }
    }
}
@'
@echo off
cd /d "%~dp0"
PythonLMU.exe --mock
pause
'@ | Set-Content (Join-Path $dist 'start_demo.bat') -Encoding ascii
@'
@echo off
cd /d "%~dp0"
PythonLMU.exe --check
pause
'@ | Set-Content (Join-Path $dist 'check.bat') -Encoding ascii
Push-Location $env:TEMP
try {
    & (Join-Path $dist 'PythonLMU.exe') --check
    if ($LASTEXITCODE -ne 0) { throw 'Frozen import/assets check failed' }
} finally { Pop-Location }
# Exclude smoke-generated logs from the distribution.
$logs = Join-Path $dist 'logs'
if (Test-Path $logs) { Remove-Item $logs -Recurse -Force }
$short = (git rev-parse --short HEAD).Trim()
$name = "PythonLMU-2.1.0-beta.6-portable-lite-$short.zip"
Compress-Archive -LiteralPath $dist -DestinationPath $name -Force
$hash = (Get-FileHash $name -Algorithm SHA256).Hash.ToLowerInvariant()
"$hash  $name" | Set-Content "$name.sha256" -Encoding ascii
