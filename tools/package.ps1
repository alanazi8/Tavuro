# Builds the app and makes the three release files in release\:
#   StreamPilot-<version>-setup.exe                  installer (Inno Setup 6, per user, no admin)
#   StreamPilot-<version>-windows-x64.zip            the app to unzip anywhere (data in %APPDATA%\StreamPilot)
#   StreamPilot-<version>-portable-windows-x64.zip   portable copy (keeps its data in its own folder)
# Needs Inno Setup 6: winget install --id JRSoftware.InnoSetup -e --scope user
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot)

$version = (Select-String -Path streampilot\__init__.py -Pattern 'APP_VERSION = "(.+)"').Matches[0].Groups[1].Value
$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe") |
    Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6 is missing: winget install --id JRSoftware.InnoSetup -e --scope user" }

.\build.ps1
New-Item -ItemType Directory -Force release | Out-Null

# Installer
& $iscc /Q "/DAppVersion=$version" installer\StreamPilot.iss
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }

# Plain zip: the built app as it is
$plain = "release\StreamPilot-$version-windows-x64.zip"
if (Test-Path $plain) { Remove-Item $plain }
Compress-Archive -Path dist\StreamPilot -DestinationPath $plain -CompressionLevel Optimal

# Portable zip: the same app plus portable.txt, which keeps its data next to it
$stage = Join-Path $env:TEMP "sp-portable-$version"
if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
New-Item -ItemType Directory $stage | Out-Null
Copy-Item dist\StreamPilot (Join-Path $stage "StreamPilot") -Recurse
Copy-Item installer\portable.txt (Join-Path $stage "StreamPilot")
$zip = "release\StreamPilot-$version-portable-windows-x64.zip"
if (Test-Path $zip) { Remove-Item $zip }
Compress-Archive -Path (Join-Path $stage "StreamPilot") -DestinationPath $zip -CompressionLevel Optimal
Remove-Item $stage -Recurse -Force

Get-ChildItem release\*$version* | ForEach-Object { "{0}  {1:N1} MB" -f $_.Name, ($_.Length / 1MB) }
