# Builds dist\StreamPilot\StreamPilot.exe (one-folder build for fast startup).
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$py = ".\.venv\Scripts\python.exe"

if (-not (Test-Path "vendor\libmpv-2.dll")) { throw "vendor\libmpv-2.dll is missing: run .\tools\update_libmpv.ps1 (see INSTALL.md)" }
if (-not (Test-Path "assets\streampilot.ico")) { & $py tools\make_icon.py }

# File details (Properties > Details): name, version and publisher, the same as the installer's, instead of blanks.
$version = (Select-String -Path streampilot\__init__.py -Pattern 'APP_VERSION = "(.+)"').Matches[0].Groups[1].Value
$v = ($version.Split(".") + @("0", "0", "0"))[0..3] -join ", "
New-Item -ItemType Directory -Force build | Out-Null
@"
VSVersionInfo(
  ffi=FixedFileInfo(filevers=($v), prodvers=($v), mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0,
                    date=(0, 0)),
  kids=[StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'alanazi8'),
      StringStruct('FileDescription', 'StreamPilot: TV, guide, movies and series player'),
      StringStruct('FileVersion', '$version'),
      StringStruct('InternalName', 'StreamPilot'),
      StringStruct('LegalCopyright', 'Free software under the GNU GPL v3 or later'),
      StringStruct('OriginalFilename', 'StreamPilot.exe'),
      StringStruct('ProductName', 'StreamPilot'),
      StringStruct('ProductVersion', '$version')])]),
        VarFileInfo([VarStruct('Translation', [1033, 1200])])]
)
"@ | Set-Content build\version_info.txt -Encoding utf8

& $py -m PyInstaller --noconfirm --clean --windowed `
    --name StreamPilot `
    --icon assets\streampilot.ico `
    --version-file build\version_info.txt `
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
