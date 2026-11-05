# Builds dist\StreamPilot\StreamPilot.exe (one-folder build for fast startup).
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$py = ".\.venv\Scripts\python.exe"

if (-not (Test-Path "vendor\libmpv-2.dll")) { throw "vendor\libmpv-2.dll is missing: run .\tools\update_libmpv.ps1 (see INSTALL.md)" }
if (-not (Test-Path "assets\streampilot.ico")) { & $py tools\make_icon.py }

& $py -m PyInstaller --noconfirm --clean --windowed `
    --name StreamPilot `
    --icon assets\streampilot.ico `
    --add-binary "vendor\libmpv-2.dll;." `
    --add-data "assets\streampilot.ico;assets" `
    --collect-data tzdata `
    --exclude-module tkinter `
    main.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }
# The licenses travel with the app (the GPL asks for it).
Copy-Item LICENSE, THIRD-PARTY-NOTICES.md dist\StreamPilot\
if (Test-Path "vendor\libmpv-release.txt") { Copy-Item "vendor\libmpv-release.txt" dist\StreamPilot\ }
Write-Host "Built: $PSScriptRoot\dist\StreamPilot\StreamPilot.exe"
