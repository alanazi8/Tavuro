# Builds the app and makes the release files in release\:
#   StreamPilot-<version>-setup.exe                  installer (Inno Setup 6, per user, no admin)
#   StreamPilot-<version>-windows-x64.zip            the app to unzip anywhere (data in %APPDATA%\StreamPilot)
#   StreamPilot-<version>-portable-windows-x64.zip   portable copy (keeps its data in its own folder)
#   StreamPilot-<version>-macos.zip                  the source for a Mac, run with run-macos.sh
#   StreamPilot-<version>-HOW TO INSTALL.txt         which file to pick, in plain steps (to share with the files)
#   StreamPilot-<version>-SHA256SUMS.txt             a fingerprint of each file, to check a download against
# Each zip has a "START HERE.txt". The Mac zip is made from the committed source (git archive), so commit first.
# Needs Inno Setup 6: winget install --id JRSoftware.InnoSetup -e --scope user
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot)

$version = (Select-String -Path streampilot\__init__.py -Pattern 'APP_VERSION = "(.+)"').Matches[0].Groups[1].Value
$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe") |
    Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6 is missing: winget install --id JRSoftware.InnoSetup -e --scope user" }
if (git status --porcelain -- streampilot main.py requirements.txt run-macos.sh) {
    throw "Commit the source first: the Mac zip is made from the last commit"
}

.\build.ps1
New-Item -ItemType Directory -Force release | Out-Null

function New-Zip($folder, $zip) {
    if (Test-Path $zip) { Remove-Item $zip }
    Compress-Archive -Path $folder -DestinationPath $zip -CompressionLevel Optimal
}

# Installer
& $iscc /Q "/DAppVersion=$version" installer\StreamPilot.iss
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }

# The two Windows zips: the built app plus START HERE.txt (and, for the portable one, portable.txt)
foreach ($portable in $false, $true) {
    $stage = Join-Path $env:TEMP "sp-zip-$version-$portable"
    if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
    New-Item -ItemType Directory $stage | Out-Null
    $app = Join-Path $stage "StreamPilot"
    Copy-Item dist\StreamPilot $app -Recurse
    Copy-Item installer\windows-start-here.txt (Join-Path $app "START HERE.txt")
    if ($portable) { Copy-Item installer\portable.txt $app }
    $name = if ($portable) { "portable-windows-x64" } else { "windows-x64" }
    New-Zip $app "release\StreamPilot-$version-$name.zip"
    Remove-Item $stage -Recurse -Force
}

# Mac: the committed source (git keeps run-macos.sh's line endings for a Mac) plus START HERE.txt
$mac = "release\StreamPilot-$version-macos.zip"
if (Test-Path $mac) { Remove-Item $mac }
git archive --format=zip --prefix=StreamPilot/ -o $mac HEAD `
    LICENSE README.md THIRD-PARTY-NOTICES.md assets main.py requirements.txt run-macos.sh streampilot
if ($LASTEXITCODE -ne 0) { throw "git archive failed" }
Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem
$archive = [IO.Compression.ZipFile]::Open((Resolve-Path $mac), "Update")
try {
    [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($archive, (Resolve-Path installer\mac-start-here.txt),
        "StreamPilot/START HERE.txt") | Out-Null
} finally { $archive.Dispose() }

# The guide to share with the files
(Get-Content installer\how-to-install.txt -Raw).Replace("{version}", $version) |
    Set-Content "release\StreamPilot-$version-HOW TO INSTALL.txt" -Encoding utf8

# Fingerprints of every file, to check a download against (how-to-install.txt says how)
$sums = "release\StreamPilot-$version-SHA256SUMS.txt"
$lines = @("SHA-256 fingerprints for StreamPilot $version. Check a download with:",
           "  Windows PowerShell:  Get-FileHash <file>        Mac Terminal:  shasum -a 256 <file>", "")
$lines += Get-ChildItem release\*$version* -Exclude *SHA256SUMS* | Sort-Object Name |
    ForEach-Object { "{0}  {1}" -f (Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLower(), $_.Name }
$lines | Set-Content $sums -Encoding utf8
Get-ChildItem release\*$version* | ForEach-Object { "{0}  {1:N1} MB" -f $_.Name, ($_.Length / 1MB) }
